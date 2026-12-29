"""Verify Context.send_message routing, InternalAgentSubStage cleanup, and tool error wrapping."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from astrbot.api.event import AstrMessageEvent, MessageChain
from astrbot.api.message_components import Plain, Video
from astrbot.api.platform import (
    AstrBotMessage,
    MessageMember,
    MessageType,
    PlatformMetadata,
)
from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.agent.tool import FunctionTool
from astrbot.core.astr_agent_runtime.tool_executor import FunctionToolExecutor
from astrbot.core.astr_agent_runtime.tools.computer_tools import FileReadTool, GrepTool
from astrbot.core.astr_agent_runtime.tools.computer_tools import (
    python as computer_python,
)
from astrbot.core.astr_agent_runtime.tools.message_tools import SendMessageToUserTool
from astrbot.core.config.default import DEFAULT_CONFIG
from astrbot.core.pipeline.process_stage.method.agent_sub_stages import internal
from astrbot.core.platform.astr_message_event import (
    current_message_event,
    event_context,
)
from astrbot.core.platform.sources.slack.slack_adapter import SlackAdapter
from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent
from astrbot.core.star.context import Context
from mcp.types import CallToolResult, TextContent
from slack_sdk.web.async_client import AsyncWebClient


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [True, False])
async def test_webchat_receives_original_reply_with_slack_enabled(chat_api, streaming):
    from astrbot.core.agent.events import TextDelta, TurnFinished, TurnResult
    from astrbot.core.agent.output import PlainOutput
    from astrbot.core.agent.runtime import AgentTurn
    from astrbot.core.platform.sources.webchat.webchat_event import WebChatMessageEvent

    message = AstrBotMessage()
    message.type = MessageType.FRIEND_MESSAGE
    message.sender = MessageMember("user", "WebChat")
    message.session_id = "web"
    event = WebChatMessageEvent(
        "hello",
        message,
        PlatformMetadata(name="webchat", id="webchat", description="WebChat"),
        "web",
    )
    turn = AgentTurn(
        SimpleNamespace(runtime_name="astrbot", id="web"), chat_api.input(event)
    )
    if streaming:
        turn.emit(TextDelta(message_id="answer", part_index=0, text="reply"))
    turn.emit(TurnFinished(result=TurnResult(content=(PlainOutput(text="reply"),))))
    replies = [
        part.text
        async for chain in internal.present_turn(
            turn, streaming=streaming, **chat_api.options(event)
        )
        for part in chain.chain
    ]
    assert replies == ["reply"]
    assert not hasattr(event, "_better_slack_chains")


@pytest.fixture
def dispatch(monkeypatch, tmp_path):
    client = AsyncWebClient(token="xoxb-test")
    client.api_call = AsyncMock(return_value={"ok": True, "ts": "1.0"})
    client.files_upload_v2 = AsyncMock(
        return_value={
            "ok": True,
            "files": [{"url_private": "https://example.com/image.png"}],
        }
    )
    adapter = object.__new__(SlackAdapter)
    adapter.web_client = client
    adapter.metadata = PlatformMetadata(name="slack", id="slack", description="Slack")
    message = AstrBotMessage()
    message.type = MessageType.GROUP_MESSAGE
    message.group_id = "C123"
    message.session_id = "C123"
    message.message_str = "test"
    message.sender = MessageMember(user_id="U123", nickname="Tester")
    message.raw_message = {"channel": "C123", "team": "T123", "thread_ts": "0.1"}
    event = SlackMessageEvent("test", message, adapter.metadata, "C123", client)
    event.role = "admin"
    monkeypatch.setattr(event.trace, "record", Mock())
    context = Context.__new__(Context)
    context.platform_manager = SimpleNamespace(platform_insts=[adapter])
    context.get_config = lambda umo: {
        "provider_settings": {"computer_use_runtime": "local"},
        "provider_ltm_settings": {"group_message_history_enable": True},
    }
    history = AsyncMock()
    context.message_history_manager = SimpleNamespace(insert_message_chain=history)
    monkeypatch.setattr("astrbot.core.utils.metrics.Metric.upload", AsyncMock())
    monkeypatch.setattr(
        "astrbot.core.astr_agent_runtime.tools.message_tools.workspace_root_for_context",
        AsyncMock(return_value=tmp_path),
    )
    monkeypatch.setattr(
        "astrbot_plugin_better_slack.src.slack_stream.time",
        SimpleNamespace(monotonic=lambda: 0.0),
    )
    image = tmp_path / "image.png"
    image.write_bytes(b"image fixture")
    return SimpleNamespace(
        event=event,
        context=context,
        client=client,
        history=history,
        tool=SendMessageToUserTool(),
        wrapper=ContextWrapper(
            context=SimpleNamespace(
                event=event,
                context=context,
                _output_turn=None,
                _output_chat=None,
                send_to_user=True,
            )
        ),
        messages=[
            {"type": "plain", "text": "Before image"},
            {"type": "image", "path": str(image)},
            {"type": "plain", "text": "After image"},
        ],
    )


@pytest.mark.asyncio
async def test_send_video_to_current_thread_by_string_session(dispatch, tmp_path):
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"video fixture")
    with event_context(dispatch.event):
        await dispatch.context.send_message(
            dispatch.event.unified_msg_origin,
            MessageChain([Video.fromFileSystem(video)]),
        )

    dispatch.client.files_upload_v2.assert_awaited_once_with(
        file=b"video fixture", filename="clip.mp4", channel="C123", thread_ts="0.1"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("streaming", [False, True], ids=["static", "streaming"])
async def test_send_message_tool_preserves_thread_and_stream_order(dispatch, streaming):
    d = dispatch

    async def chunks():
        if streaming:
            yield MessageChain([Plain("Opening")])
            yield MessageChain([Plain(" tail")])
        result = await d.tool.call(d.wrapper, messages=d.messages)
        assert result == "Message sent to session slack:GroupMessage:C123"
        if streaming:
            yield MessageChain([Plain("Final")])

    with event_context(d.event):
        if streaming:
            await asyncio.wait_for(d.event.send_streaming(chunks()), timeout=3)
        else:
            async for _ in chunks():
                pass

    calls = d.client.api_call.await_args_list
    assert [call.args[0] for call in calls] == (
        [
            "chat.startStream",
            "chat.appendStream",
            "chat.stopStream",
            "chat.postMessage",
            "chat.startStream",
            "chat.stopStream",
        ]
        if streaming
        else ["chat.postMessage"]
    )
    assert all(
        call.kwargs["json"]["thread_ts"] == "0.1"
        for call in calls
        if call.args[0] in {"chat.postMessage", "chat.startStream"}
    )
    d.history.assert_awaited_once()


@pytest.mark.asyncio
async def test_send_message_tool_failure_does_not_fallback_or_record_history(dispatch):
    d = dispatch
    d.client.api_call.side_effect = TimeoutError("Delivery unknown")
    with event_context(d.event):
        (result,) = [
            item
            async for item in FunctionToolExecutor.execute(
                d.tool, d.wrapper, messages=d.messages
            )
        ]
    assert isinstance(result, CallToolResult)
    assert result.isError is True
    assert result.content[0].text.startswith("error: failed to send message")
    d.client.api_call.assert_awaited_once()
    assert d.client.api_call.await_args.kwargs["json"]["thread_ts"] == "0.1"
    d.history.assert_not_awaited()
    assert (
        not d.event._execution_active
        and current_message_event.get() is None
        and d.event._stream is None
    )


@pytest.mark.asyncio
async def test_internal_agent_sub_stage_closes_present_turn_on_failure(
    monkeypatch, chat_api
):
    from contextlib import aclosing
    from copy import deepcopy

    from astrbot.core.agent.events import TextDelta, TurnResult
    from astrbot.core.agent.runtime import AgentSession
    from astrbot_plugin_better_slack.src.config_state import update_settings

    update_settings({"agent_status": True})
    config = deepcopy(DEFAULT_CONFIG)
    config["provider_settings"]["streaming_response"] = True
    plugin_ctx = MagicMock()
    plugin_ctx.get_config.return_value = config
    plugin_ctx.get_locale = AsyncMock(return_value="zh-CN")

    client = AsyncWebClient(token="xoxb-test")
    client.api_call = AsyncMock(return_value={"ok": True})
    message = AstrBotMessage()
    message.type = MessageType.GROUP_MESSAGE
    message.group_id = "C123"
    message.session_id = "C123"
    message.message_str = "hello"
    message.message = [Plain("hello")]
    message.sender = MessageMember(user_id="U123", nickname="Tester")
    message.raw_message = {"channel": "C123", "team": "T123", "thread_ts": "0.1"}
    event = SlackMessageEvent(
        "hello",
        message,
        PlatformMetadata(
            name="slack",
            id="slack",
            description="Slack",
            support_streaming_message=True,
        ),
        "C123",
        client,
    )
    event.send_typing = AsyncMock()
    event.stop_typing = AsyncMock()

    step_closed = asyncio.Event()

    class HangingSession(AgentSession):
        async def execute_turn(self, turn):
            try:
                turn.emit(TextDelta(message_id="reply", part_index=0, text="Before"))
                await asyncio.Event().wait()
                return TurnResult()
            finally:
                step_closed.set()

        async def history(self):
            return []

    session = chat_api.session(HangingSession, "conv", event)
    if chat_api.separate_event:
        from astrbot.core.agent_service import AgentService

        plugin_ctx.agent = AgentService(None, {})
        plugin_ctx.agent.open_chat_session = AsyncMock(return_value=session)
    runtime = SimpleNamespace(
        active_turn=lambda umo: None,
        open_session=AsyncMock(return_value=session),
    )
    ctx = SimpleNamespace(
        astrbot_config=config,
        plugin_manager=SimpleNamespace(context=plugin_ctx),
        agent_runtimes={"astrbot": runtime},
    )
    monkeypatch.setattr(
        internal,
        "prepare_agent_input",
        AsyncMock(return_value=chat_api.input(event)),
    )
    monkeypatch.setattr(internal, "admit_agent_input", AsyncMock(return_value=True))

    stage = internal.InternalAgentSubStage()
    await stage.initialize(ctx)

    try:
        async with aclosing(stage.process(event, "")) as stages:
            await stages.__anext__()
            chunk = await event.get_result().async_stream.__anext__()
            assert chunk.chain[0].text == "Before"
            assert event._better_slack_chains is not None
            assert event._agent_turn is not None
        await asyncio.wait_for(step_closed.wait(), timeout=2)
        assert event._better_slack_chains is None
        assert event._agent_turn is None
        assert [
            call.kwargs["json"]["status"] for call in client.api_call.await_args_list
        ] == ["processing", "active"]
    finally:
        await session.close()


@pytest.mark.asyncio
async def test_tool_error_patch_wraps_python_error(dispatch):
    result = await computer_python.handle_result(
        {
            "data": {
                "error": "ZeroDivisionError: division by zero",
                "output": {"text": ""},
            }
        },
        dispatch.wrapper.context,
    )
    assert isinstance(result, CallToolResult)
    assert result.isError is True
    assert "ZeroDivisionError" in result.content[0].text


@pytest.mark.asyncio
async def test_execute_local_avoids_duplicate_error_when_core_already_reports(dispatch):
    core_err = CallToolResult(
        isError=True,
        content=[
            TextContent(
                type="text", text="Direct tool delivery failed or is unconfirmed: boom"
            )
        ],
    )

    async def handler(event):
        yield core_err
        yield event.plain_result("direct reply")

    dispatch.client.api_call.side_effect = RuntimeError("boom")
    tool = FunctionTool(
        name="probe",
        description="probe",
        parameters={"type": "object", "properties": {}},
        handler=handler,
    )
    items = [
        item async for item in FunctionToolExecutor.execute(tool, dispatch.wrapper)
    ]
    dispatch.client.api_call.assert_awaited_once()
    assert items == [core_err, None]


@pytest.mark.asyncio
async def test_log_contents_are_not_file_read_errors(dispatch, tmp_path, monkeypatch):
    from astrbot.core.astr_agent_runtime.tools.computer_tools import fs

    monkeypatch.setattr(fs, "get_booter", AsyncMock())
    monkeypatch.setattr(
        fs, "workspace_root_for_context", AsyncMock(return_value=tmp_path)
    )
    log = tmp_path / "build.log"
    log.write_text("Error: build failed\nSee logs\n")
    for path in (log, tmp_path / "missing.log"):
        (result,) = [
            item
            async for item in FunctionToolExecutor.execute(
                FileReadTool(), dispatch.wrapper, path=str(path)
            )
        ]
        assert result.isError is (path != log), result
        if path == log:
            assert result.content[0].text == log.read_text()


@pytest.mark.asyncio
async def test_tool_errors_follow_the_executing_event(dispatch):
    other = AstrMessageEvent(
        "test",
        dispatch.event.message_obj,
        PlatformMetadata(name="webchat", id="webchat", description="WebChat"),
        "C123",
    )
    tool = GrepTool()

    async def run(event):
        ctx = ContextWrapper(context=SimpleNamespace(event=event))
        (result,) = [
            item async for item in FunctionToolExecutor.execute(tool, ctx, pattern="")
        ]
        return result

    with event_context(dispatch.event):
        slack, webchat = await asyncio.gather(run(dispatch.event), run(other))
    assert slack.isError and not webchat.isError
    assert slack.content == webchat.content
