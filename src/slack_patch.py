"""Runtime patches for SlackMessageEvent, SlackAdapter, and SlackWebhookClient."""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from contextlib import aclosing, nullcontext
from contextvars import ContextVar
from functools import wraps
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, MessageChain
from astrbot.api.message_components import (
    ActionRow,
    At,
    File,
    Image,
    Plain,
    Record,
    Reply,
    Video,
)
from astrbot.api.platform import Platform
from astrbot.core.config.default import CONFIG_METADATA_2
from astrbot.core.platform.astr_message_event import current_message_event
from astrbot.core.platform.register import platform_registry
from astrbot.core.platform.sources.slack.client import SlackWebhookClient
from astrbot.core.platform.sources.slack.slack_adapter import SlackAdapter
from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent
from astrbot.core.utils.media_utils import MediaResolver
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient
from starlette.responses import Response

from .config_state import SETTINGS
from .slack_activity import reaction_message, stop_session
from .slack_data import SlackDataMessage, include_tables
from .slack_markdown import split_slack_markdown
from .slack_stream import SlackMessageStream, slack_api_request
from .slack_threads import prepare_thread, reply_target, reply_visible, session_target
from .tool_error_patch import record_direct_send_error

_STATE_ATTR = "_better_slack_slack_patch_state"
_PENDING_503: ContextVar[list[bool] | None] = ContextVar(
    "_better_slack_pending_503", default=None
)
_BLOCK_FORMAT_ERRORS = {
    "invalid_blocks",
    "invalid_blocks_format",
    "msg_blocks_too_long",
    "msg_too_long",
    "too_many_blocks",
}


def ensure_event_attrs(event: SlackMessageEvent) -> None:
    """Lazily initialize streaming/coordination state on existing Slack events."""
    if not hasattr(event, "_stream"):
        event._stream = None
    if not hasattr(event, "_agent_turn"):
        event._agent_turn = None
    if not hasattr(event, "_output_task"):
        event._output_task = None
    if not hasattr(event, "_output_consumed"):
        event._output_consumed = 0
    if not hasattr(event, "_output_changed"):
        event._output_changed = asyncio.Event()
    if not hasattr(event, "native_task_cards"):
        event.native_task_cards = False


def _ensure_adapter_dedup_attrs(adapter: SlackAdapter) -> None:
    if not hasattr(adapter, "_pending_event_ids"):
        adapter._pending_event_ids = set()
    if not hasattr(adapter, "_seen_event_ids"):
        adapter._seen_event_ids = OrderedDict()


def _compute_native_task_cards(event: SlackMessageEvent, requested: bool) -> bool:
    return bool(
        SETTINGS.enable_progressive_streaming
        and requested
        and reply_target(event).thread
    )


def _turn_event_count(turn: Any) -> int:
    count = getattr(turn, "event_count", None)
    if isinstance(count, int):
        return count
    events = getattr(turn, "_events", None)
    return len(events) if events is not None else 0


async def _parse_slack_blocks(
    message_chain: MessageChain,
    web_client: AsyncWebClient,
    channel_id: str | None = None,
    plain_texts: set[str] | None = None,
    thread_ts: str | None = None,
):
    """Build Slack blocks and upload audio and video to the destination conversation."""
    blocks = []
    text_content = ""
    fallback_text = ""
    plain_texts = (plain_texts or set()) | {
        segment.text for segment in message_chain.chain if isinstance(segment, Plain)
    }

    for segment in message_chain.chain:
        if isinstance(segment, Plain):
            text_content += segment.text
            fallback_text += segment.text
        elif isinstance(segment, At):
            text_content += f"<@{segment.qq}>"
        elif isinstance(segment, (Record, Video)):
            try:
                if not channel_id:
                    raise ValueError("Slack media upload requires a destination.")
                if channel_id.startswith(("U", "W")):
                    response = await web_client.conversations_open(users=channel_id)
                    channel_id = response["channel"]["id"]
                audio = isinstance(segment, Record)
                media = MediaResolver(
                    await segment._resolve_file_source(),
                    media_type="audio" if audio else "video",
                )
                async with media.as_path(
                    target_format="wav" if audio else None
                ) as resolved:
                    response = await web_client.files_upload_v2(
                        file=await asyncio.to_thread(resolved.path.read_bytes),
                        filename=resolved.path.name,
                        channel=channel_id,
                        **({"thread_ts": thread_ts} if thread_ts else {}),
                    )
                if not response["ok"]:
                    raise RuntimeError(response.get("error", "Media upload failed"))
            except Exception:
                if isinstance(segment, Video):
                    raise
                logger.warning("Slack audio upload failed.", exc_info=True)
                if segment.text not in plain_texts:
                    text_content += segment.text or "[Audio]"
        else:
            if text_content.strip():
                blocks.append(
                    {
                        "type": "section",
                        "text": {"type": "mrkdwn", "text": text_content},
                    }
                )
                text_content = ""

            block = await SlackMessageEvent._from_segment_to_slack_block(
                segment, web_client
            )
            if block:
                blocks.append(block)
            if isinstance(segment, ActionRow):
                fallback_text += segment.fallback_text or " / ".join(
                    button.label for button in segment.buttons
                )

    if text_content.strip():
        blocks.append(
            {"type": "section", "text": {"type": "mrkdwn", "text": text_content}}
        )

    if any(isinstance(segment, ActionRow) for segment in message_chain.chain):
        return blocks, fallback_text
    return blocks, "" if blocks else text_content


async def _send_message_enhanced(
    message: MessageChain,
    web_client: AsyncWebClient,
    channel_id: str,
    plain_texts: set[str] | None = None,
    thread_ts: str | None = None,
) -> None:
    """Send native Markdown text or image messages with a legacy block fallback."""
    destination: dict[str, Any] = {"channel": channel_id}
    if thread_ts:
        destination["thread_ts"] = thread_ts

    if isinstance(message, SlackDataMessage):
        body = {"text": message.get_plain_text(), "mrkdwn": False}
        try:
            await slack_api_request(
                web_client,
                "chat_postMessage",
                **destination,
                **body,
                blocks=[message.block],
            )
        except SlackApiError as exc:
            if exc.response.get("error") not in _BLOCK_FORMAT_ERRORS | {
                "feature_not_enabled"
            }:
                raise
            await slack_api_request(
                web_client, "chat_postMessage", **destination, **body
            )
        return

    if all(isinstance(segment, (Plain, Reply, At)) for segment in message.chain):
        content = "".join(
            segment.text if isinstance(segment, Plain) else f"<@{segment.qq}>"
            for segment in message.chain
            if isinstance(segment, (Plain, At))
        )
        if not content.strip():
            return
        for part in split_slack_markdown(content):
            if not part.strip():
                continue
            if not SETTINGS.enable_progressive_streaming:
                await slack_api_request(
                    web_client, "chat_postMessage", **destination, text=part
                )
                continue
            try:
                await slack_api_request(
                    web_client,
                    "chat_postMessage",
                    **destination,
                    markdown_text=part,
                )
            except SlackApiError as error:
                if error.response.get("error") != "no_text":
                    raise
                await slack_api_request(
                    web_client,
                    "chat_postMessage",
                    **destination,
                    text=part,
                    mrkdwn=False,
                )
        return

    plain_texts = (plain_texts or set()) | {
        segment.text for segment in message.chain if isinstance(segment, Plain)
    }
    if (
        sum(
            len(segment.text) if isinstance(segment, Plain) else len(f"<@{segment.qq}>")
            for segment in message.chain
            if isinstance(segment, (Plain, At))
        )
        > 12_000
    ):
        pending = []
        for segment in message.chain:
            if isinstance(segment, (Plain, Reply, At)):
                pending.append(segment)
                continue
            if pending:
                await _send_message_enhanced(
                    message.derive(pending),
                    web_client,
                    channel_id,
                    plain_texts,
                    thread_ts,
                )
                pending = []
            await _send_message_enhanced(
                message.derive([segment]),
                web_client,
                channel_id,
                plain_texts,
                thread_ts,
            )
        if pending:
            await _send_message_enhanced(
                message.derive(pending),
                web_client,
                channel_id,
                plain_texts,
                thread_ts,
            )
        return

    chains = []
    start = 0
    for index, segment in enumerate(message.chain):
        if isinstance(segment, (Record, Video)):
            if start < index:
                chains.append(message.derive(message.chain[start:index]))
            chains.append(message.derive([segment]))
            start = index + 1
    if start < len(message.chain):
        chains.append(message.derive(message.chain[start:]))

    for chain in chains:
        blocks, text = await _parse_slack_blocks(
            chain,
            web_client,
            channel_id=channel_id,
            plain_texts=plain_texts,
            thread_ts=thread_ts,
        )
        if not blocks and not text.strip():
            continue

        if any(block["type"] == "image" for block in blocks) and all(
            isinstance(segment, (Plain, Reply, At, Image)) for segment in chain.chain
        ):
            markdown_length = sum(
                len(block["text"]["text"])
                for block in blocks
                if block["type"] == "section"
            )
            if SETTINGS.enable_progressive_streaming and 0 < markdown_length <= 12_000:
                markdown_blocks = [
                    {"type": "markdown", "text": block["text"]["text"]}
                    if block["type"] == "section"
                    else block
                    for block in blocks
                ]
                fallback_text = "\n\n".join(
                    block["text"]
                    if block["type"] == "markdown"
                    else f"[{block['alt_text']}]"
                    for block in markdown_blocks
                )
                try:
                    await slack_api_request(
                        web_client,
                        "chat_postMessage",
                        **destination,
                        text=fallback_text,
                        blocks=markdown_blocks,
                    )
                except SlackApiError as error:
                    if error.response.get("error") not in _BLOCK_FORMAT_ERRORS:
                        raise
                else:
                    continue

        try:
            await slack_api_request(
                web_client,
                "chat_postMessage",
                **destination,
                text=text,
                blocks=blocks or None,
            )
        except SlackApiError as error:
            if error.response.get("error") not in _BLOCK_FORMAT_ERRORS:
                raise
            parts = []
            for segment in chain.chain:
                if isinstance(segment, Plain):
                    parts.append(segment.text)
                elif isinstance(segment, At):
                    parts.append(f"<@{segment.qq}>")
                elif isinstance(segment, File):
                    parts.append(f" [文件: {segment.name}] ")
                elif isinstance(segment, Image):
                    parts.append(" [图片] ")
                elif isinstance(segment, ActionRow):
                    parts.append(
                        segment.fallback_text
                        or " / ".join(button.label for button in segment.buttons)
                    )
                elif isinstance(segment, Record) and segment.text not in plain_texts:
                    parts.append(segment.text or "[Audio]")
            await slack_api_request(
                web_client,
                "chat_postMessage",
                **destination,
                text="".join(parts),
            )


def _sync_platform_metadata(active: bool) -> dict[str, bool]:
    """Update Slack streaming capability flags in registry & metadata schema."""
    saved: dict[str, bool] = {}
    for pm in platform_registry:
        if pm.name == "slack":
            saved["registry"] = pm.support_streaming_message
            pm.support_streaming_message = (
                active and SETTINGS.enable_progressive_streaming
            )
    try:
        platform_group = CONFIG_METADATA_2["platform_group"]["metadata"]["platform"]
        tmpl = platform_group["config_template"]["Slack"]
        items = platform_group["items"]
        if active:
            if "slack_native_task_cards" not in tmpl:
                tmpl["slack_native_task_cards"] = False
                saved["added_tmpl"] = True
            if "slack_native_task_cards" not in items:
                items["slack_native_task_cards"] = {
                    "description": "Slack 任务进度卡片",
                    "type": "bool",
                    "hint": "在已有 Slack 线程的流式回复中展示工具执行进度（可选）；不支持原生卡片的工作区会回退为原地编辑的文本进度。",
                    "obvious_hint": False,
                }
                saved["added_item"] = True
    except (KeyError, TypeError):
        logger.debug("Skipping Slack metadata schema sync.", exc_info=True)
    return saved


def _restore_platform_metadata(saved: dict[str, bool]) -> None:
    if "registry" in saved:
        for pm in platform_registry:
            if pm.name == "slack":
                pm.support_streaming_message = saved["registry"]
    try:
        platform_group = CONFIG_METADATA_2["platform_group"]["metadata"]["platform"]
        if saved.get("added_tmpl"):
            platform_group["config_template"]["Slack"].pop(
                "slack_native_task_cards", None
            )
        if saved.get("added_item"):
            platform_group["items"].pop("slack_native_task_cards", None)
    except (KeyError, TypeError):
        logger.debug("Skipping Slack metadata schema restore.", exc_info=True)


def rebind_running_adapters(context: Any, *, active: bool) -> None:
    """Sync live SlackAdapter instances on plugin initialize/terminate."""
    pm = getattr(context, "platform_manager", None)
    insts = getattr(pm, "platform_insts", None) or []
    for inst in insts:
        if not isinstance(inst, SlackAdapter):
            continue
        if active:
            _ensure_adapter_dedup_attrs(inst)
            if not hasattr(inst, "_better_slack_orig_streaming"):
                inst._better_slack_orig_streaming = (
                    inst.metadata.support_streaming_message
                )
            inst.metadata.support_streaming_message = (
                True
                if SETTINGS.enable_progressive_streaming
                else inst._better_slack_orig_streaming
            )
            if getattr(inst, "webhook_client", None) is not None:
                inst.webhook_client.event_handler = inst._handle_webhook_event
            if getattr(inst, "socket_client", None) is not None:
                inst.socket_client.event_handler = inst._handle_socket_event
        else:
            if hasattr(inst, "_better_slack_orig_streaming"):
                inst.metadata.support_streaming_message = (
                    inst._better_slack_orig_streaming
                )


def install(current_context: Callable[[], Any]) -> Callable[[], None]:
    """Install runtime patches on SlackMessageEvent, SlackAdapter, and SlackWebhookClient."""
    state = getattr(SlackMessageEvent, _STATE_ATTR, None)
    first_install = state is None
    if state is None:
        state = {"active": False, "generation": None}

    def event_init(original, self, *args, native_task_cards: bool = False, **kwargs):
        original(self, *args, **kwargs)
        ensure_event_attrs(self)
        requested = bool(SETTINGS.native_task_cards or native_task_cards)
        self.native_task_cards = _compute_native_task_cards(self, requested)

    def bind_agent_turn(self, turn: Any | None) -> None:
        ensure_event_attrs(self)
        if not state["active"]:
            self._agent_turn = None
            return
        self._agent_turn = turn
        self._output_task = asyncio.current_task() if turn is not None else None
        self._output_consumed = 0
        self._output_changed.set()

    async def iter_agent_output(self, turn: Any) -> AsyncIterator[Any]:
        ensure_event_attrs(self)
        if not state["active"]:
            async with aclosing(turn.events()) as outputs:
                async for output in outputs:
                    yield output
            return
        if self._agent_turn is turn:
            self._output_task = asyncio.current_task()
        async with aclosing(turn.events()) as outputs:
            async for output in outputs:
                yield output
                if self._agent_turn is turn:
                    self._output_consumed += 1
                    self._output_changed.set()

    async def event_send(original, self, message: MessageChain) -> None:
        try:
            if (
                not SETTINGS.enable_progressive_streaming
                and not isinstance(message, SlackDataMessage)
                and not (SETTINGS.route_threads and reply_target(self).thread)
            ):
                await original(self, message)
                reply_visible(self)
                return
            await deliver_to_event(self, message)
            await AstrMessageEvent.send(self, message)
        except Exception as exc:
            if message.type == "tool_direct_result":
                record_direct_send_error(exc)
            raise

    async def deliver_to_event(self, message: MessageChain) -> None:
        ensure_event_attrs(self)
        turn = self._agent_turn
        if (
            turn is not None
            and asyncio.current_task() is not self._output_task
            and (
                self._stream is None or asyncio.current_task() is not self._stream.task
            )
        ):
            boundary = _turn_event_count(turn)
            while self._output_consumed < boundary:
                self._output_changed.clear()
                if self._agent_turn is not turn:
                    raise RuntimeError("Slack output presentation has ended")
                await self._output_changed.wait()
        stream = self._stream
        external = stream is not None and asyncio.current_task() is not stream.task
        async with stream.lock if external else nullcontext():
            if external:
                try:
                    await stream._flush(final=True)
                except (Exception, asyncio.CancelledError) as exc:
                    stream.error = exc
                    raise
            result = self.get_result()
            plain_texts = {
                segment.text
                for segment in (result.chain if result else [])
                if isinstance(segment, Plain)
            }
            target = reply_target(self)
            await _send_message_enhanced(
                message,
                self.web_client,
                channel_id=target.channel,
                plain_texts=plain_texts,
                thread_ts=target.thread,
            )
            reply_visible(self)

    async def event_send_streaming(
        original,
        self,
        generator: AsyncGenerator,
        use_fallback: bool = False,
    ):
        if not SETTINGS.enable_progressive_streaming:
            return await original(self, generator, use_fallback)
        ensure_event_attrs(self)
        self._stream = SlackMessageStream(self)
        try:
            await self._stream.run(generator)
        finally:
            self._stream = None
            stream_obj = getattr(self.get_result(), "async_stream", None)
            close_stream = (
                getattr(stream_obj, "aclose", None)
                if stream_obj is not None and stream_obj is not generator
                else None
            )
            if close_stream is not None:
                await close_stream()
        return await AstrMessageEvent.send_streaming(self, generator, use_fallback)

    def event_outline_chain(original, self, chain):
        if (
            chain
            and len(chain) == 1
            and isinstance(getattr(chain[0], "data", None), dict)
            and getattr(chain[0], "type", None) == "json"
            and set(chain[0].data.keys()) <= {"id", "name", "is_error", "at"}
        ):
            return ""
        return original(self, chain)

    def adapter_init(original, self, *args, **kwargs):
        original(self, *args, **kwargs)
        _ensure_adapter_dedup_attrs(self)
        self._better_slack_orig_streaming = self.metadata.support_streaming_message
        if SETTINGS.enable_progressive_streaming:
            self.metadata.support_streaming_message = True

    def adapter_meta(original, self):
        meta = original(self)
        if state["active"] and SETTINGS.enable_progressive_streaming:
            meta.support_streaming_message = True
        elif hasattr(self, "_better_slack_orig_streaming"):
            meta.support_streaming_message = self._better_slack_orig_streaming
        return meta

    async def adapter_send_by_session(original, self, session, message_chain):
        event = current_message_event.get()
        if (
            isinstance(event, SlackMessageEvent)
            and (SETTINGS.enable_progressive_streaming or SETTINGS.route_threads)
            and event._execution_active
            and event.unified_msg_origin == str(session)
            and isinstance(event.message_obj.raw_message, dict)
            and (
                reply_target(event).thread
                or getattr(event, "_stream", None) is not None
                or getattr(event, "_agent_turn", None) is not None
            )
        ):
            # Context.send_message owns tracing and history for session sends.
            await deliver_to_event(event, message_chain)
            event._has_send_oper = True
            return await Platform.send_by_session(self, session, message_chain)
        if target := session_target(session.session_id):
            channel, thread = target
            await _send_message_enhanced(
                message_chain, self.web_client, channel, thread_ts=thread
            )
            return await Platform.send_by_session(self, session, message_chain)
        return await original(self, session, message_chain)

    def adapter_create_event(original, self, message):
        if SETTINGS.native_data_blocks and isinstance(message.raw_message, dict):
            include_tables(message)
        event = original(self, message)
        ensure_event_attrs(event)
        requested = bool(
            SETTINGS.native_task_cards
            or (
                isinstance(getattr(self, "config", None), dict)
                and self.config.get("slack_native_task_cards", False)
            )
        )
        event.native_task_cards = _compute_native_task_cards(event, requested)
        if (
            SETTINGS.thread_sessions
            or SETTINGS.thread_followups
            or SETTINGS.reaction_triggers
        ):
            prepare_thread(event, self, current_context())
        return event

    async def adapter_handle_socket_event(original, self, req):
        if req.type == "events_api" and (
            SETTINGS.enable_event_dedup
            or SETTINGS.agent_status
            or SETTINGS.reaction_triggers
        ):
            await self._handle_webhook_event(req.payload)
            return None
        return await original(self, req)

    async def adapter_handle_webhook_event(original, self, event_data: dict):
        event = event_data.get("event", {})
        kind = event.get("type")
        if kind == "agent_session_stopped" and SETTINGS.agent_status:
            stop_session(self.web_client, event)
            return None
        reaction = kind == "reaction_added" and bool(SETTINGS.reaction_triggers)
        if not reaction and (
            not SETTINGS.enable_event_dedup or kind not in {"message", "app_mention"}
        ):
            return await original(self, event_data)
        _ensure_adapter_dedup_attrs(self)
        if event.get("subtype") in {
            "bot_message",
            "message_changed",
            "message_deleted",
        } or event.get("bot_id"):
            return None

        event_id = event_data.get("event_id") if SETTINGS.enable_event_dedup else None
        if not isinstance(event_id, str):
            event_id = None
        elif kind == "app_mention" or (
            kind == "message" and f"<@{self.bot_self_id}>" in event.get("text", "")
        ):
            # Subscribing to both message.channels and app_mention can produce
            # two different event IDs for the same mention.
            event_id = f"mention:{event['channel']}:{event['ts']}"
        now = time.monotonic()
        while self._seen_event_ids:
            _, seen_at = next(iter(self._seen_event_ids.items()))
            if now - seen_at < 600:
                break
            self._seen_event_ids.popitem(last=False)
        if event_id:
            if event_id in self._pending_event_ids:
                flag = _PENDING_503.get()
                if flag is not None:
                    flag[0] = True
                return False
            if event_id in self._seen_event_ids:
                return None
            self._pending_event_ids.add(event_id)
        try:
            abm = (
                await reaction_message(self, event)
                if reaction
                else await self.convert_message(event)
            )
            if abm:
                await self.handle_msg(abm)
                if event_id:
                    self._seen_event_ids[event_id] = time.monotonic()
                    if len(self._seen_event_ids) > 10_000:
                        self._seen_event_ids.popitem(last=False)
        finally:
            if event_id:
                self._pending_event_ids.discard(event_id)
        return None

    async def webhook_handle_callback(original, self, req):
        if not SETTINGS.enable_event_dedup:
            return await original(self, req)
        flag = [False]
        token = _PENDING_503.set(flag)
        try:
            response = await original(self, req)
            if flag[0]:
                return Response("Event is still being processed", status_code=503)
            return response
        finally:
            _PENDING_503.reset(token)

    generation = object()

    def wrap_sync(key: str, orig: Any):
        @wraps(orig)
        def wrapper(*args, **kwargs):
            if state["active"]:
                return state[key](orig, *args, **kwargs)
            return orig(*args, **kwargs)

        return wrapper

    def wrap_async(key: str, orig: Any):
        @wraps(orig)
        async def wrapper(*args, **kwargs):
            if state["active"]:
                return await state[key](orig, *args, **kwargs)
            return await orig(*args, **kwargs)

        return wrapper

    handlers = {
        "active": True,
        "generation": generation,
        "settings": SETTINGS,
        "send_message": _send_message_enhanced,
        "event_init": event_init,
        "event_send": event_send,
        "event_send_streaming": event_send_streaming,
        "event_outline_chain": event_outline_chain,
        "adapter_init": adapter_init,
        "adapter_meta": adapter_meta,
        "adapter_send_by_session": adapter_send_by_session,
        "adapter_create_event": adapter_create_event,
        "adapter_handle_socket_event": adapter_handle_socket_event,
        "adapter_handle_webhook_event": adapter_handle_webhook_event,
        "webhook_handle_callback": webhook_handle_callback,
    }

    if first_install:
        state.update({**handlers, "active": False})
        installed: list[tuple[Any, str, Any, Any]] = []
        patches = [
            (SlackMessageEvent, "__init__", "event_init", "sync"),
            (SlackMessageEvent, "send", "event_send", "async"),
            (SlackMessageEvent, "send_streaming", "event_send_streaming", "async"),
            (SlackMessageEvent, "_outline_chain", "event_outline_chain", "sync"),
            (SlackAdapter, "__init__", "adapter_init", "sync"),
            (SlackAdapter, "meta", "adapter_meta", "sync"),
            (SlackAdapter, "send_by_session", "adapter_send_by_session", "async"),
            (SlackAdapter, "create_event", "adapter_create_event", "sync"),
            (
                SlackAdapter,
                "_handle_socket_event",
                "adapter_handle_socket_event",
                "async",
            ),
            (
                SlackAdapter,
                "_handle_webhook_event",
                "adapter_handle_webhook_event",
                "async",
            ),
            (SlackWebhookClient, "handle_callback", "webhook_handle_callback", "async"),
        ]
        try:
            for target, attr, key, mode in patches:
                raw = target.__dict__.get(attr) or getattr(target, attr)
                dispatch = (
                    wrap_sync(key, raw) if mode == "sync" else wrap_async(key, raw)
                )
                setattr(target, attr, dispatch)
                installed.append((target, attr, raw, dispatch))
            if "bind_agent_turn" not in SlackMessageEvent.__dict__:
                SlackMessageEvent.bind_agent_turn = bind_agent_turn
            if "iter_agent_output" not in SlackMessageEvent.__dict__:
                SlackMessageEvent.iter_agent_output = iter_agent_output
            original_send = SlackMessageEvent._send_message

            @wraps(original_send)
            async def send_message(*args, **kwargs):
                if state["active"] and state["settings"].enable_progressive_streaming:
                    return await state["send_message"](*args, **kwargs)
                return await original_send(*args, **kwargs)

            dispatcher = staticmethod(send_message)
            installed.append(
                (
                    SlackMessageEvent,
                    "_send_message",
                    SlackMessageEvent.__dict__["_send_message"],
                    dispatcher,
                )
            )
            SlackMessageEvent._send_message = dispatcher
            setattr(SlackMessageEvent, _STATE_ATTR, state)
        except Exception:
            for target, attr, raw, dispatch in reversed(installed):
                if target.__dict__.get(attr) is dispatch:
                    setattr(target, attr, raw)
            raise

    state.update(handlers)
    saved_meta = _sync_platform_metadata(True)

    def remove() -> None:
        if state["generation"] is generation:
            state["active"] = False
            _restore_platform_metadata(saved_meta)

    return remove
