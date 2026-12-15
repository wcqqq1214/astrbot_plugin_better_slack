"""Slack reply destinations, conversation scope and thread wake rules."""

from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any
from weakref import WeakKeyDictionary

from astrbot.api.message_components import At
from astrbot.core.event_bus import UNIQUE_SESSION_ID_BUILDERS
from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent

from .config_state import SETTINGS

_THREAD_SESSION = re.compile(r"(?:[UW][A-Z0-9]+_)?([CDG][A-Z0-9]+)~(\d+\.\d+)")
_COMMANDS = {"stop", "reset", "new", "stats", "model"}
_PARTICIPATED: WeakKeyDictionary = WeakKeyDictionary()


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


def reply_visible(event: SlackMessageEvent) -> None:
    """Remember participation only after a successful delivery."""
    activity = getattr(event, "_better_slack_activity", None)
    if activity:
        activity.visible()
    if not SETTINGS.thread_followups or event.is_private_chat():
        return
    target = reply_target(event)
    if target.thread:
        threads = _PARTICIPATED.setdefault(event.web_client, OrderedDict())
        key = (target.channel, target.thread)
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
    manager = getattr(context, "astrbot_config_mgr", None)
    if SETTINGS.thread_sessions:
        settings = (
            manager.get_conf(event.unified_msg_origin)["platform_settings"]
            if manager
            else adapter.settings
        )
        isolated = bool(settings.get("unique_session") and not event.is_private_chat())
        base = (
            UNIQUE_SESSION_ID_BUILDERS["slack"](event) if isolated else event.session_id
        )
        # A DM's normal session identifies a user, but threaded sends require a D ID.
        prefix = f"{base}_{target.channel}" if event.is_private_chat() else base
        sid = f"{prefix}~{target.thread}"
        origin = event.unified_msg_origin.rsplit(":", 1)[0]
        # Compare the parent with the thread's base profile. Thread-level
        # overrides (e.g. !model) must not change its routing on the next turn.
        if manager:
            profile_id = manager.get_conf_info(f"{origin}:{sid}")["id"]
            if manager.get_conf(f"{origin}:{base}") is not manager.confs[profile_id]:
                return
        event.session_id = sid
        event.set_extra("_session_resolved", True)
        event.set_extra("_session_isolated", isolated)
        event.set_extra("better_slack_thread_session", True)

    if not target.in_thread or raw.get("type") == "block_actions":
        return
    if raw.get("better_slack_reaction"):
        event.is_wake = event.is_at_or_wake_command = True
        return

    mentions = {str(part.qq) for part in event.get_messages() if isinstance(part, At)}
    if mentions and event.get_self_id() not in mentions:
        return
    text = event.message_str.strip()
    if SETTINGS.thread_commands and event.get_extra("better_slack_thread_session"):
        command, _, args = text.partition(" ")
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
        # Let AstrBot consume explicit prefixes and handle its normal command syntax.
        if manager and text.startswith(
            tuple(manager.get_conf(event.unified_msg_origin)["wake_prefix"])
        ):
            return
        event.is_wake = event.is_at_or_wake_command = True
