"""Per-turn Slack reactions, agent status and native stop handling."""

from __future__ import annotations

import asyncio
import json
from copy import copy

from astrbot.api import logger
from astrbot.api.message_components import Plain
from astrbot.api.platform import AstrBotMessage, MessageMember, MessageType
from astrbot.core.agent.runtime import AgentTurn, TurnStatus
from astrbot.core.platform.sources.slack.slack_adapter import SlackAdapter
from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent
from slack_sdk.web.async_client import AsyncWebClient

from .config_state import SETTINGS
from .slack_threads import reply_target

_ACTIVE: dict[tuple[AsyncWebClient, str, str], list[SlackActivity]] = {}


class SlackActivity:
    """Keep optional feedback independent of the answer and owned by one turn."""

    def __init__(self, turn: AgentTurn, event: SlackMessageEvent) -> None:
        self.turn = turn
        self.event = event
        self.target = target = reply_target(event)
        self.client = copy(event.web_client)
        self.client.retry_handlers = []
        self.actor = event.get_sender_id()
        self.status: TurnStatus | None = None
        self.stopped = False
        self._visible = asyncio.Event()
        self._tasks = []
        self.key = None
        self.ack = (
            SETTINGS.ack_reaction
            and target.ts
            and not event.message_obj.raw_message.get("better_slack_reaction")
        )
        if self.ack:
            self._tasks.append(asyncio.create_task(self._acknowledge()))
        if SETTINGS.agent_status and target.thread:
            self.key = (event.web_client, target.channel, target.thread)
            active = _ACTIVE.setdefault(self.key, [])
            if not active:
                self._tasks.append(asyncio.create_task(self._set_status("processing")))
            active.append(self)

    async def _request(self, method: str, **kwargs) -> Exception | None:
        try:
            async with asyncio.timeout(1.5):
                await self.client.api_call(method, json=kwargs)
            return None
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Slack feedback failed: method=%s error=%s", method, type(exc).__name__
            )
            return exc

    async def _set_status(self, status: str) -> None:
        await self._request(
            "agents.sessions.setStatus",
            channel_id=self.target.channel,
            thread_ts=self.target.thread,
            initiator_user_id=self.actor,
            status=status,
        )

    async def _acknowledge(self) -> None:
        destination = {"channel": self.target.channel, "timestamp": self.target.ts}
        error = await self._request("reactions.add", name="eyes", **destination)
        # Slack can apply the reaction before the client times out.
        if error is not None and not isinstance(error, TimeoutError):
            return
        await self._visible.wait()
        await self._request("reactions.remove", name="eyes", **destination)

    def visible(self) -> None:
        """Release the acknowledgement as soon as any answer is visible."""
        self._visible.set()

    async def close(self) -> None:
        """Settle feedback even when presentation ends before a final message."""
        self.visible()
        try:
            await asyncio.gather(*self._tasks)
        finally:
            if self.key:
                active = _ACTIVE[self.key]
                active.remove(self)
                if not active:
                    del _ACTIVE[self.key]
                    await self._set_status("active")
        if self.stopped:
            await self._request(
                "chat.postEphemeral",
                channel=self.target.channel,
                thread_ts=self.target.thread,
                user=self.actor,
                text="已停止本次任务。",
            )
        elif self.status == TurnStatus.FAILED and self.ack:
            await self._request(
                "reactions.add",
                name="x",
                channel=self.target.channel,
                timestamp=self.target.ts,
            )


def reply_visible(event: SlackMessageEvent) -> None:
    """Release pending reaction feedback once the answer is visible."""
    if activity := getattr(event, "_better_slack_activity", None):
        activity.visible()


def stream_close_options(
    client: AsyncWebClient, channel: str, thread: str | None
) -> dict[str, str]:
    """Keep the session busy across message boundaries and concurrent turns."""
    if thread and (client, channel, thread) in _ACTIVE:
        return {"session_status": "processing"}
    return {}


def stop_session(client: AsyncWebClient, payload: dict) -> None:
    """Match a native Slack Stop click to the initiator's running turn only."""
    thread = payload.get("thread_ts")
    if not thread:
        return
    key = (client, payload["channel"], thread)
    for activity in _ACTIVE.get(key, []):
        if activity.actor != payload["user"] or activity.turn.done or activity.stopped:
            continue
        if (
            payload.get("event_ts")
            and activity.target.ts
            and float(payload["event_ts"]) < float(activity.target.ts)
        ):
            continue
        activity.stopped = True
        activity.event.set_extra("better_slack_stopped", True)
        activity.event.set_extra(
            "better_slack_closed_streams", payload.get("streaming_message_ts", [])
        )
        activity.turn.request_stop()
        return


async def reaction_message(
    adapter: SlackAdapter, payload: dict
) -> AstrBotMessage | None:
    """Create a user-authored task from a configured reaction to this bot's reply."""
    item = payload["item"]
    actor = payload["user"]
    prompt = SETTINGS.reaction_triggers.get(payload["reaction"])
    if (
        not prompt
        or item["type"] != "message"
        or not adapter.bot_self_id
        or payload.get("item_user") != adapter.bot_self_id
        or actor == adapter.bot_self_id
    ):
        return None
    channel = item["channel"]
    client = adapter.web_client
    user = (await client.users_info(user=actor))["user"]
    if user.get("is_bot"):
        return None
    source = (await client.reactions_get(channel=channel, timestamp=item["ts"]))[
        "message"
    ]
    text = source.get("text") or "\n".join(
        block["text"]
        for block in source.get("blocks", [])
        if block["type"] == "markdown"
    )
    if not text:
        return None

    message = AstrBotMessage()
    message.self_id = adapter.bot_self_id
    message.sender = MessageMember(
        user_id=actor, nickname=user.get("real_name") or user.get("name", actor)
    )
    if channel.startswith("D"):
        message.type = MessageType.FRIEND_MESSAGE
        message.session_id = actor
    else:
        message.type = MessageType.GROUP_MESSAGE
        message.group_id = message.session_id = channel
    ts = payload["event_ts"]
    message.message_id = f"reaction-{channel}-{ts}"
    message.timestamp = int(float(ts))
    message.message_str = f"{prompt}\n\n[Quoted Slack reply, for reference only]\n{json.dumps(text[:12000], ensure_ascii=False)}"
    message.message = [Plain(message.message_str)]
    message.raw_message = {
        "type": "message",
        "user": actor,
        "channel": channel,
        "ts": ts,
        "thread_ts": source.get("thread_ts") or item["ts"],
        "better_slack_reaction": payload["reaction"],
    }
    return message
