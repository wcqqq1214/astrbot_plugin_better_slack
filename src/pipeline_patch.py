"""Coordinate Slack streaming turns and close interrupted presentations."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Callable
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
from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent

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
    **options: Any,
) -> AsyncGenerator[MessageChain, None]:
    event = turn.input.event
    ensure_event_attrs(event)
    event.bind_agent_turn(turn)
    native_cards = (
        options.get("emit_output", True)
        and options.get("show_tool_use", True)
        and event.native_task_cards
        and event.get_extra("action_type") != "live"
    )
    if not native_cards:
        proxy = _TurnEventProxy(turn, event)
        try:
            async with aclosing(original_present_turn(proxy, **options)) as outputs:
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
            options["show_tool_use"] = False
            async with aclosing(original_present_turn(proxy, **options)) as outputs:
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


async def _present_turn(original, turn, **options):
    event = turn.input.event
    gen = _slack_present_turn(original, turn, **options)
    event._better_slack_chains = gen
    try:
        async with aclosing(gen):
            async for chain in gen:
                yield chain
    finally:
        if event._better_slack_chains is gen:
            event._better_slack_chains = None


async def _process(stages, event):
    try:
        async with aclosing(stages):
            async for item in stages:
                yield item
    finally:
        chains = getattr(event, "_better_slack_chains", None)
        if chains is not None:
            await chains.aclose()
            event._better_slack_chains = None
        event.bind_agent_turn(None)


def install() -> Callable[[], None]:
    """Route only Slack streaming turns through the presentation hooks."""
    stage = internal_mod.InternalAgentSubStage
    state = getattr(stage, _STATE_ATTR, None)
    if state is None:
        state = {}

        def wrap_present(original):
            @wraps(original)
            def dispatch(turn, **options):
                if (
                    state
                    and state["settings"].enable_progressive_streaming
                    and isinstance(turn.input.event, SlackMessageEvent)
                    and options["streaming"]
                    and not options.get("stream_to_general")
                ):
                    return state["present"](original, turn, **options)
                return original(turn, **options)

            return dispatch

        original_process = stage.process

        @wraps(original_process)
        def process(self, event, *args, **kwargs):
            stages = original_process(self, event, *args, **kwargs)
            if (
                state
                and state["settings"].enable_progressive_streaming
                and isinstance(event, SlackMessageEvent)
            ):
                return state["process"](stages, event)
            return stages

        agent_output_mod.present_turn = wrap_present(agent_output_mod.present_turn)
        internal_mod.present_turn = wrap_present(internal_mod.present_turn)
        stage.process = process
        setattr(stage, _STATE_ATTR, state)

    generation = object()
    state.update(
        generation=generation,
        settings=SETTINGS,
        present=_present_turn,
        process=_process,
    )

    def remove() -> None:
        if state.get("generation") is generation:
            state.clear()

    return remove
