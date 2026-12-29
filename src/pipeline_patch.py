"""Coordinate Slack streaming turns and close interrupted presentations."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing
from functools import wraps
from typing import Any

import astrbot.core.agent_output as agent_output_mod
from astrbot.core.agent.events import (
    ToolFinished,
    ToolRejected,
    ToolStarted,
    TurnFinished,
    TurnStarted,
)
from astrbot.core.agent.runtime import TurnStatus
from astrbot.core.message.components import Json
from astrbot.core.message.message_event_result import MessageChain
from astrbot.core.pipeline.process_stage.method.agent_sub_stages import (
    internal as internal_mod,
)
from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent

from .config_state import SETTINGS
from .slack_activity import SlackActivity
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
        feedback: bool = False,
    ) -> None:
        self._turn = turn
        self._event = event
        self._on_tool_event = on_tool_event
        self._feedback = feedback

    def __getattr__(self, name: str) -> Any:
        return getattr(self._turn, name)

    async def events(self) -> AsyncGenerator[Any, None]:
        async with aclosing(self._event.iter_agent_output(self._turn)) as outputs:
            async for output in outputs:
                if self._feedback:
                    if isinstance(output.payload, TurnStarted):
                        self._event._better_slack_activity = SlackActivity(
                            self._turn, self._event
                        )
                    elif isinstance(output.payload, TurnFinished) and (
                        activity := getattr(self._event, "_better_slack_activity", None)
                    ):
                        activity.status = output.payload.result.status
                if self._on_tool_event is not None:
                    await self._on_tool_event(output)
                yield output


async def _slack_present_turn(
    original_present_turn: Any,
    turn: Any,
    slack_event: SlackMessageEvent,
    progressive: bool,
    **options: Any,
) -> AsyncGenerator[MessageChain, None]:
    ensure_event_attrs(slack_event)
    if progressive:
        slack_event.bind_agent_turn(turn)
    feedback = options.get("emit_output", True) and (
        SETTINGS.ack_reaction or SETTINGS.agent_status
    )
    native_cards = (
        progressive
        and options.get("emit_output", True)
        and options.get("show_tool_use", True)
        and slack_event.native_task_cards
        and slack_event.get_extra("action_type") != "live"
    )
    if not native_cards:
        proxy = _TurnEventProxy(turn, slack_event, feedback=feedback)
        async with aclosing(original_present_turn(proxy, **options)) as outputs:
            async for chain in outputs:
                yield chain
        return

    out_q: asyncio.Queue[Any] = asyncio.Queue()
    sentinel = object()

    async def emit_sync(chain: MessageChain) -> None:
        out_q.put_nowait(chain)
        await out_q.join()

    async def on_tool_event(output: Any) -> None:
        payload = output.payload
        if not isinstance(payload, (ToolStarted, ToolFinished, ToolRejected)):
            return
        rejected = isinstance(payload, ToolRejected)
        task_id = payload.call_id if rejected else payload.execution_id
        detail = {"id": task_id, "at": output.created_at.timestamp()}
        if isinstance(payload, (ToolStarted, ToolRejected)):
            await emit_sync(
                MessageChain(
                    type="tool_call",
                    chain=[Json(data={**detail, "name": payload.name})],
                )
            )
        if isinstance(payload, (ToolFinished, ToolRejected)):
            failed = rejected or payload.status != TurnStatus.COMPLETED
            await emit_sync(
                MessageChain(
                    type="tool_call_result",
                    chain=[Json(data={**detail, "is_error": failed})],
                )
            )

    proxy = _TurnEventProxy(
        turn, slack_event, on_tool_event=on_tool_event, feedback=feedback
    )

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


def _present_turn(original, turn, **options):
    # New Core passes the platform event separately. Only older turns own it.
    event = (
        options["event"]
        if "event" in options
        else getattr(getattr(turn, "input", None), "event", None)
    )
    if not isinstance(event, SlackMessageEvent):
        return original(turn, **options)
    progressive = (
        SETTINGS.enable_progressive_streaming
        and options["streaming"]
        and not options.get("stream_to_general")
    )
    if not progressive and not (SETTINGS.ack_reaction or SETTINGS.agent_status):
        return original(turn, **options)

    async def present():
        try:
            async with aclosing(
                _slack_present_turn(original, turn, event, progressive, **options)
            ) as chains:
                async for chain in chains:
                    if not event.get_extra("better_slack_stopped"):
                        yield chain
        finally:
            event.bind_agent_turn(None)
            if event._better_slack_chains is gen:
                event._better_slack_chains = None
            if activity := getattr(event, "_better_slack_activity", None):
                event._better_slack_activity = None
                await activity.close()

    # The pipeline must be able to close the generator that owns feedback
    # cleanup while the consumer is suspended at a yield.
    gen = present()
    event._better_slack_chains = gen
    return gen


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
    """Route only Slack streaming or feedback turns through presentation hooks."""
    stage = internal_mod.InternalAgentSubStage
    state = getattr(stage, _STATE_ATTR, None)
    # Pre-1.1.3 wrappers dereference input.event before calling the handler.
    # Leave them inert on hot upgrades, including under other plugins' wrappers.
    if state and "route" not in state:
        state["active"] = False
        state = None
    if not state:
        state = {"active": False}

        def wrap_present(original):
            @wraps(original)
            def dispatch(turn, **options):
                if state["active"]:
                    return state["route"](original, turn, **options)
                return original(turn, **options)

            return dispatch

        original_process = stage.process

        @wraps(original_process)
        def process(self, event, *args, **kwargs):
            stages = original_process(self, event, *args, **kwargs)
            if (
                state["active"]
                and isinstance(event, SlackMessageEvent)
                and state["settings"].present_turns
            ):
                return state["process"](stages, event)
            return stages

        agent_output_mod.present_turn = wrap_present(agent_output_mod.present_turn)
        internal_mod.present_turn = wrap_present(internal_mod.present_turn)
        stage.process = process
        setattr(stage, _STATE_ATTR, state)

    generation = object()
    state.update(
        active=True,
        settings=SETTINGS,
        generation=generation,
        route=_present_turn,
        process=_process,
    )

    def remove() -> None:
        if state.get("generation") is generation:
            state["active"] = False

    return remove
