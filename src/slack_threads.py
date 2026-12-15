"""Slack reply destinations, conversation scope and thread wake rules."""

from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any
from weakref import WeakKeyDictionary

from astrbot.api import AstrBotConfig
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.message_components import At
from astrbot.core.event_bus import UNIQUE_SESSION_ID_BUILDERS
from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent
from slack_sdk.web.async_client import AsyncWebClient

from .config_state import SETTINGS

_THREAD_SESSION = re.compile(r"(?:[UW][A-Z0-9]+_)?([CDG][A-Z0-9]+)~(\d+\.\d+)")
_COMMANDS = {"stop", "reset", "new", "stats", "model"}
_PARTICIPATED: WeakKeyDictionary = WeakKeyDictionary()


class SlackFollowup(filter.CustomFilter):
    """Select only Slack messages admitted for a conversational reply."""

    def filter(self, event: AstrMessageEvent, cfg: AstrBotConfig) -> bool:
        """Let AstrBot handle explicit prefixes and mentions first."""
        return (
            isinstance(event, SlackMessageEvent)
            and not event.is_at_or_wake_command
            and event.get_extra("better_slack_followup", False)
        )


@dataclass(frozen=True, slots=True)
class SlackReply:
    """Slack conversation, source message and optional parent message."""

    channel: str
    ts: str | None
    thread: str | None
    team: str | None

    @property
    def in_thread(self) -> bool:
        """Whether the source itself was a threaded reply."""
        return bool(self.thread and self.thread != self.ts)


def reply_target(event: SlackMessageEvent) -> SlackReply:
    """Resolve a message or block action without rewriting Slack's payload."""
    raw = getattr(event.message_obj, "raw_message", None)
    raw = raw if isinstance(raw, dict) else {}
    source = raw.get("message") or raw
    container = raw.get("container") or {}
    channel = raw.get("channel") or event.get_group_id() or event.get_sender_id()
    if isinstance(channel, dict):
        channel = channel["id"]
    ts = source.get("ts") or container.get("message_ts")
    thread = source.get("thread_ts") or container.get("thread_ts")
    if not thread or thread == ts:
        auto = SETTINGS.reply_mode == "always" or (
            SETTINGS.reply_mode == "channel" and not event.is_private_chat()
        )
        thread = ts if auto else None
    team = raw.get("user_team") or raw.get("team")
    if isinstance(team, dict):
        team = team["id"]
    return SlackReply(channel, ts, thread, team)


def session_target(session_id: str) -> tuple[str, str] | None:
    """Read the destination from a persisted Slack thread session."""
    match = _THREAD_SESSION.fullmatch(session_id)
    return (match[1], match[2]) if match else None


def remember_thread(client: AsyncWebClient, channel: str, thread: str | None) -> None:
    """Allow follow-ups after a successful channel reply, including delayed sends."""
    if not SETTINGS.thread_followups or not thread or channel.startswith("D"):
        return
    threads = _PARTICIPATED.setdefault(client, OrderedDict())
    key = (channel, thread)
    threads[key] = None
    threads.move_to_end(key)
    if len(threads) > 2048:
        threads.popitem(last=False)


def prepare_thread(event: SlackMessageEvent, adapter: Any, context: Any) -> None:
    """Resolve thread sessions before EventBus and apply Slack-only wake rules."""
    target = reply_target(event)
    if not target.thread:
        return

    raw = event.message_obj.raw_message
    if SETTINGS.thread_sessions:
        manager = getattr(context, "astrbot_config_mgr", None)
        parent = manager.get_conf(event.unified_msg_origin) if manager else None
        settings = (
            parent["platform_settings"] if parent is not None else adapter.settings
        )
        isolated = bool(settings.get("unique_session") and not event.is_private_chat())
        base = (
            UNIQUE_SESSION_ID_BUILDERS["slack"](event) if isolated else event.session_id
        )
        # A DM's normal session identifies a user, but threaded sends require a D ID.
        prefix = f"{base}_{target.channel}" if event.is_private_chat() else base
        sid = f"{prefix}~{target.thread}"
        # Compare the parent with the thread's base profile. Thread-level
        # overrides (e.g. !model) must not change its routing on the next turn.
        same_profile = True
        if manager:
            origin = event.unified_msg_origin.rsplit(":", 1)[0]
            if isolated:
                parent = manager.get_conf(f"{origin}:{base}")
            profile_id = manager.get_conf_info(f"{origin}:{sid}")["id"]
            same_profile = parent is manager.confs[profile_id]
        if same_profile:
            event.session_id = sid
            event.set_extra("_session_resolved", True)
            event.set_extra("_session_isolated", isolated)
            event.set_extra("better_slack_thread_session", True)

    if not target.in_thread or raw.get("type") == "block_actions":
        return
    if raw.get("better_slack_reaction"):
        # Synthetic task text must skip prefix parsing, including in DMs.
        event.is_wake = True
        event.set_extra("better_slack_followup", True)
        return

    mentions = {str(part.qq) for part in event.get_messages() if isinstance(part, At)}
    if mentions and event.get_self_id() not in mentions:
        return
    if SETTINGS.thread_commands and event.get_extra("better_slack_thread_session"):
        command, _, args = event.message_str.strip().partition(" ")
        if command.startswith("!") and command[1:] in _COMMANDS:
            name = "provider" if command == "!model" else command[1:]
            event.message_str = f"{name} {args}".strip()
            event.is_wake = event.is_at_or_wake_command = True
            return
    if not SETTINGS.thread_followups or event.is_private_chat() or mentions:
        return
    participated = (target.channel, target.thread) in _PARTICIPATED.get(
        event.web_client, {}
    )
    if participated or (
        event.get_self_id() and raw.get("parent_user_id") == event.get_self_id()
    ):
        event.set_extra("better_slack_followup", True)
