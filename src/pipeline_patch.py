"""Runtime patches for present_turn, InternalAgentSubStage, and Context.send_message."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from contextlib import aclosing
from functools import wraps
from typing import Any

import astrbot.core.agent_output as agent_output_mod
from astrbot.core.agent.events import ToolFinished, ToolRejected, ToolStarted
from astrbot.core.agent.runtime import TurnStatus
from astrbot.core.message.components import Json
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.pipeline.process_stage.method.agent_sub_stages import (
    internal as internal_mod,
)
from astrbot.core.platform.astr_message_event import current_message_event
from astrbot.core.platform.message_session import MessageSession
from astrbot.core.platform.message_type import MessageType
from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent
from astrbot.core.star.context import Context

from .config_state import SETTINGS
from .slack_patch import ensure_event_attrs

_STATE_ATTR = "_better_slack_pipeline_patch_state"


class _TurnEventProxy:
    """Wrap AgentTurn so present_turn consumes via SlackMessageEvent.iter_agent_output."""

    def __init__(
        self,
        turn: Any,
        event: SlackMessageEvent,
        *,
        on_tool_event: Any = None,
    ) -> None:
        self._turn = turn
        self._event = event
        self._on_tool_event = on_tool_event

    def __getattr__(self, name: str) -> Any:
        return getattr(self._turn, name)

    async def events(self) -> AsyncGenerator[Any, None]:
        async with aclosing(self._event.iter_agent_output(self._turn)) as outputs:
            async for output in outputs:
                if self._on_tool_event is not None:
                    await self._on_tool_event(output.payload)
                yield output


async def _slack_present_turn(
    original_present_turn: Any,
    turn: Any,
    *,
    streaming: bool,
    emit_output: bool = True,
    stream_to_general: bool = False,
    show_tool_use: bool = True,
    show_tool_call_result: bool = False,
    show_reasoning: bool = False,
    buffer_intermediate_messages: bool = False,
    context: Any = None,
) -> AsyncGenerator[MessageChain, None]:
    event = turn.input.event
    ensure_event_attrs(event)
    event.bind_agent_turn(turn)
    native_cards = (
        emit_output
        and show_tool_use
        and getattr(event, "native_task_cards", False) is True
        and event.get_extra("action_type") != "live"
    )
    if not native_cards:
        proxy = _TurnEventProxy(turn, event)
        try:
            async with aclosing(
                original_present_turn(
                    proxy,
                    streaming=streaming,
                    emit_output=emit_output,
                    stream_to_general=stream_to_general,
                    show_tool_use=show_tool_use,
                    show_tool_call_result=show_tool_call_result,
                    show_reasoning=show_reasoning,
                    buffer_intermediate_messages=buffer_intermediate_messages,
                    context=context,
                )
            ) as outputs:
                async for chain in outputs:
                    yield chain
        finally:
            event.bind_agent_turn(None)
        return

    out_q: asyncio.Queue[Any] = asyncio.Queue()
    sentinel = object()

    async def emit_sync(chain: MessageChain) -> None:
        out_q.put_nowait(chain)
        await out_q.join()

    async def on_tool_event(payload: Any) -> None:
        if isinstance(payload, ToolStarted):
            await emit_sync(
                MessageChain(
                    type="tool_call",
                    chain=[
                        Json(data={"id": payload.execution_id, "name": payload.name})
                    ],
                )
            )
        elif isinstance(payload, (ToolFinished, ToolRejected)):
            task_id = (
                payload.execution_id
                if isinstance(payload, ToolFinished)
                else payload.call_id
            )
            if isinstance(payload, ToolRejected):
                await emit_sync(
                    MessageChain(
                        type="tool_call",
                        chain=[Json(data={"id": task_id, "name": payload.name})],
                    )
                )
            await emit_sync(
                MessageChain(
                    type="tool_call_result",
                    chain=[
                        Json(
                            data={
                                "id": task_id,
                                "is_error": isinstance(payload, ToolRejected)
                                or payload.status != TurnStatus.COMPLETED,
                            }
                        )
                    ],
                )
            )

    proxy = _TurnEventProxy(turn, event, on_tool_event=on_tool_event)

    async def produce() -> None:
        try:
            async with aclosing(
                original_present_turn(
                    proxy,
                    streaming=streaming,
                    emit_output=emit_output,
                    stream_to_general=stream_to_general,
                    show_tool_use=False,
                    show_tool_call_result=show_tool_call_result,
                    show_reasoning=show_reasoning,
                    buffer_intermediate_messages=buffer_intermediate_messages,
                    context=context,
                )
            ) as outputs:
                async for chain in outputs:
                    await emit_sync(chain)
        finally:
            out_q.put_nowait(sentinel)

    producer = asyncio.create_task(produce())
    try:
        while True:
            item = await out_q.get()
            if item is sentinel:
                out_q.task_done()
                break
            try:
                yield item
            finally:
                out_q.task_done()
        await producer
    finally:
        producer.cancel()
        await asyncio.gather(producer, return_exceptions=True)
        event.bind_agent_turn(None)


def install() -> callable:
    """Install pipeline, present_turn, and Context.send_message runtime hooks."""
    state = getattr(Context, _STATE_ATTR, None)
    first_install = state is None
    if first_install:
        state = {"active": False, "generation": None}

    async def present_turn_handler(
        original,
        turn: Any,
        *,
        streaming: bool,
        emit_output: bool = True,
        stream_to_general: bool = False,
        show_tool_use: bool = True,
        show_tool_call_result: bool = False,
        show_reasoning: bool = False,
        buffer_intermediate_messages: bool = False,
        context: Any = None,
    ) -> AsyncGenerator[MessageChain, None]:
        event = turn.input.event
        if not (
            SETTINGS.enable_progressive_streaming
            and isinstance(event, SlackMessageEvent)
            and streaming
            and not stream_to_general
        ):
            async with aclosing(
                original(
                    turn,
                    streaming=streaming,
                    emit_output=emit_output,
                    stream_to_general=stream_to_general,
                    show_tool_use=show_tool_use,
                    show_tool_call_result=show_tool_call_result,
                    show_reasoning=show_reasoning,
                    buffer_intermediate_messages=buffer_intermediate_messages,
                    context=context,
                )
            ) as outputs:
                async for chain in outputs:
                    yield chain
            return

        gen = _slack_present_turn(
            original,
            turn,
            streaming=streaming,
            emit_output=emit_output,
            stream_to_general=stream_to_general,
            show_tool_use=show_tool_use,
            show_tool_call_result=show_tool_call_result,
            show_reasoning=show_reasoning,
            buffer_intermediate_messages=buffer_intermediate_messages,
            context=context,
        )
        event._better_slack_chains = gen
        try:
            async with aclosing(gen) as outputs:
                async for chain in outputs:
                    yield chain
        finally:
            if getattr(event, "_better_slack_chains", None) is gen:
                event._better_slack_chains = None

    async def internal_process_handler(original, self, event, *args, **kwargs):
        try:
            async with aclosing(original(self, event, *args, **kwargs)) as stages:
                async for item in stages:
                    yield item
        finally:
            chains = getattr(event, "_better_slack_chains", None)
            if chains is not None:
                event._better_slack_chains = None
                await chains.aclose()
            if isinstance(event, SlackMessageEvent):
                event.bind_agent_turn(None)

    async def send_message_handler(
        original,
        self,
        session: str | MessageSession,
        message_chain: MessageChain,
    ) -> bool:
        if not SETTINGS.enable_progressive_streaming:
            return await original(self, session, message_chain)
        event = current_message_event.get()
        if not (
            isinstance(event, SlackMessageEvent)
            and getattr(event, "_execution_active", False)
            and event.get_platform_name() == "slack"
            and event.unified_msg_origin == str(session)
            and isinstance(getattr(event.message_obj, "raw_message", None), dict)
            and (
                bool(event.message_obj.raw_message.get("thread_ts"))
                or getattr(event, "_stream", None) is not None
                or getattr(event, "_agent_turn", None) is not None
            )
        ):
            return await original(self, session, message_chain)

        if isinstance(session, str):
            session = MessageSession.from_str(session)
        for platform in self.platform_manager.platform_insts:
            if platform.meta().id == session.platform_name:
                if platform.meta().name != "slack":
                    return await original(self, session, message_chain)
                await event.send(message_chain)
                settings = self.get_config(umo=str(session)).get(
                    "provider_ltm_settings",
                    {},
                )
                if session.message_type == MessageType.GROUP_MESSAGE and settings.get(
                    "group_message_history_enable", False
                ):
                    try:
                        await self.message_history_manager.insert_message_chain(
                            platform_id=session.platform_id,
                            user_id=str(session),
                            message_chain=message_chain,
                            role="bot",
                            sender_id="bot",
                            sender_name="bot",
                            max_messages=max(
                                1,
                                int(settings.get("group_message_max_cnt", 300)),
                            ),
                        )
                    except Exception as exc:  # noqa: BLE001
                        from astrbot.api import logger

                        logger.warning(
                            "Failed to insert Slack group message history: %s",
                            exc,
                        )
                return True
        return False

    generation = object()
    handlers = {
        "active": True,
        "generation": generation,
        "present_turn": present_turn_handler,
        "internal_process": internal_process_handler,
        "send_message": send_message_handler,
    }

    if first_install:
        state.update({**handlers, "active": False})
        orig_present_turn = agent_output_mod.present_turn
        orig_internal_present_turn = internal_mod.present_turn
        orig_internal_process = internal_mod.InternalAgentSubStage.process
        orig_send_message = Context.send_message

        @wraps(orig_present_turn)
        async def present_turn_dispatch(*args, **kwargs):
            if state["active"]:
                async with aclosing(
                    state["present_turn"](orig_present_turn, *args, **kwargs)
                ) as outputs:
                    async for item in outputs:
                        yield item
            else:
                async with aclosing(orig_present_turn(*args, **kwargs)) as outputs:
                    async for item in outputs:
                        yield item

        @wraps(orig_internal_process)
        async def internal_process_dispatch(self, event, *args, **kwargs):
            if state["active"]:
                async with aclosing(
                    state["internal_process"](
                        orig_internal_process, self, event, *args, **kwargs
                    )
                ) as stages:
                    async for item in stages:
                        yield item
            else:
                async with aclosing(
                    orig_internal_process(self, event, *args, **kwargs)
                ) as stages:
                    async for item in stages:
                        yield item

        @wraps(orig_send_message)
        async def send_message_dispatch(self, session, message_chain):
            if state["active"]:
                return await state["send_message"](
                    orig_send_message, self, session, message_chain
                )
            return await orig_send_message(self, session, message_chain)

        installed: list[tuple[Any, str, Any, Any]] = []
        try:
            agent_output_mod.present_turn = present_turn_dispatch
            installed.append(
                (
                    agent_output_mod,
                    "present_turn",
                    orig_present_turn,
                    present_turn_dispatch,
                )
            )
            internal_mod.present_turn = present_turn_dispatch
            installed.append(
                (
                    internal_mod,
                    "present_turn",
                    orig_internal_present_turn,
                    present_turn_dispatch,
                )
            )
            internal_mod.InternalAgentSubStage.process = internal_process_dispatch
            installed.append(
                (
                    internal_mod.InternalAgentSubStage,
                    "process",
                    orig_internal_process,
                    internal_process_dispatch,
                )
            )
            Context.send_message = send_message_dispatch
            installed.append(
                (Context, "send_message", orig_send_message, send_message_dispatch)
            )
            setattr(Context, _STATE_ATTR, state)
        except Exception:
            for target, attr, raw, dispatch in reversed(installed):
                if getattr(target, attr, None) is dispatch:
                    setattr(target, attr, raw)
            raise

    state.update(handlers)

    def remove() -> None:
        if state["generation"] is generation:
            state["active"] = False

    return remove
