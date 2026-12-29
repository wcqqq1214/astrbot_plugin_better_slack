"""Verify Slack task progress cards and fallback behavior."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, Mock

import pytest
from astrbot.api.event import MessageChain
from astrbot.api.message_components import Image, Json, Plain
from astrbot.api.platform import (
    AstrBotMessage,
    MessageMember,
    MessageType,
    PlatformMetadata,
)
from astrbot.core import agent_output
from astrbot.core.agent.hooks import BaseAgentRunHooks
from astrbot.core.agent.run_context import ContextWrapper
from astrbot.core.agent.runners.tool_loop_agent_runner import ToolLoopAgentRunner
from astrbot.core.agent.tool import FunctionTool, ToolSet
from astrbot.core.astr_agent_runtime.tool_executor import FunctionToolExecutor
from astrbot.core.message.message_event_result import (
    MessageEventResult,
    ResultContentType,
)
from astrbot.core.pipeline.respond.stage import RespondStage
from astrbot.core.platform.sources.slack.slack_adapter import SlackAdapter
from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent
from astrbot.core.provider.entities import LLMResponse, ProviderRequest
from astrbot_plugin_better_slack.src.config_state import update_settings
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient


@pytest.fixture
def thread_event(monkeypatch):
    message = AstrBotMessage()
    message.type = MessageType.GROUP_MESSAGE
    message.group_id = "C123"
    message.sender = MessageMember(user_id="U123", nickname="Tester")
    message.raw_message = {"channel": "C123", "team": "T123", "thread_ts": "0.1"}
    client = AsyncWebClient(token="xoxb-test")
    client.api_call = AsyncMock(return_value={"ok": True, "ts": "1.0"})
    event = SlackMessageEvent(
        "test",
        message,
        PlatformMetadata(name="slack", id="slack", description="Slack"),
        "C123",
        client,
    )
    event.native_task_cards = True
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr(
        "astrbot_plugin_better_slack.src.slack_stream.time",
        SimpleNamespace(monotonic=lambda: clock.now),
    )
    monkeypatch.setattr(
        "astrbot.core.pipeline.respond.stage.call_event_hook",
        AsyncMock(return_value=False),
    )
    return SimpleNamespace(event=event, api=client.api_call, clock=clock)


async def _send_through_respond(event, chunks):
    event.set_result(
        MessageEventResult(
            result_content_type=ResultContentType.STREAMING_RESULT,
            async_stream=chunks,
        )
    )
    stage = RespondStage()
    stage.config = {}
    await stage.process(event)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "outcome",
    ["success", "exception", "mcp_error", "direct_rejected", "off", "hidden", "tts"],
)
async def test_task_cards_through_real_tool_runner_and_respond(
    thread_event, outcome, chat_api
):
    from mcp.types import CallToolResult, TextContent

    thread_event.event.native_task_cards = outcome != "off"
    enabled = outcome not in {"off", "hidden", "tts"}
    requests = []

    async def api(method, **kwargs):
        body = kwargs["json"]
        requests.append((method, body))
        if "blocks" in body and outcome == "direct_rejected":
            raise SlackApiError("image rejected", {"error": "channel_not_found"})
        return {"ok": True, "ts": body.get("ts", str(len(requests)))}

    thread_event.api.side_effect = api

    async def handler(event):
        if outcome == "exception":
            raise ValueError("controlled tool failure")
        if outcome == "mcp_error":
            return CallToolResult(
                isError=True, content=[TextContent(type="text", text="failed")]
            )
        if outcome == "direct_rejected":
            event.set_result(
                MessageEventResult(chain=[Image.fromURL("https://example.com/t.png")])
            )
            return None
        await event.send(MessageChain([Image.fromURL("https://example.com/t.png")]))
        return "success"

    tool = FunctionTool(
        name="probe",
        description="probe",
        parameters={"type": "object", "properties": {}},
        handler=handler,
    )
    if outcome == "tts":
        thread_event.event.set_extra("action_type", "live")
    provider = SimpleNamespace(
        provider_config={},
        get_model=lambda: "test",
        meta=lambda: SimpleNamespace(type="test"),
    )
    runner = ToolLoopAgentRunner()
    ctx = ContextWrapper(
        context=SimpleNamespace(
            event=thread_event.event,
            context=SimpleNamespace(),
            _output_turn=None,
            _output_chat=None,
            send_to_user=True,
        )
    )
    await runner.reset(
        provider=provider,
        request=ProviderRequest(prompt="test", func_tool=ToolSet([tool])),
        run_context=ctx,
        tool_executor=FunctionToolExecutor(),
        agent_hooks=BaseAgentRunHooks(),
        streaming=True,
    )
    calls = 0

    async def text_chat_stream(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            yield LLMResponse(
                role="assistant",
                is_chunk=False,
                tools_call_name=["probe"],
                tools_call_args=[{}],
                tools_call_ids=["call-1"],
            )
            return
        yield LLMResponse(
            role="assistant", is_chunk=True, result_chain=MessageChain([Plain("Final")])
        )
        yield LLMResponse(
            role="assistant",
            is_chunk=False,
            result_chain=MessageChain([Plain("Final")]),
        )

    provider.text_chat_stream = text_chat_stream
    from astrbot.core.astr_agent_runtime.session import NativeAgentSession
    from astrbot.core.config.default import DEFAULT_CONFIG

    plugin_ctx = MagicMock()
    plugin_ctx.get_config.return_value = DEFAULT_CONFIG
    plugin_ctx.get_locale = AsyncMock(return_value="zh-CN")
    if chat_api.separate_event:
        session = NativeAgentSession("conv")
        session.prepare(runner, max_steps=6)
    else:
        from astrbot.core.astr_agent_runtime.main_agent import MainAgentBuildResult

        session = NativeAgentSession(
            SimpleNamespace(context=plugin_ctx, _active_main={}),
            "conv",
            thread_event.event.unified_msg_origin,
        )
        session._prepare_turn = AsyncMock(
            return_value=MainAgentBuildResult(runner, runner.req, provider)
        )
    turn = await session.run_turn(chat_api.input(thread_event.event))
    thread_event.event.bind_agent_turn(turn)
    try:
        await _send_through_respond(
            thread_event.event,
            agent_output.present_turn(
                turn,
                streaming=True,
                show_tool_use=outcome != "hidden",
                context=plugin_ctx,
                **chat_api.options(thread_event.event),
            ),
        )
    finally:
        await session.close()
        thread_event.event.bind_agent_turn(None)

    plan_starts = [b for _, b in requests if b.get("task_display_mode") == "plan"]
    assert len(plan_starts) == (1 if enabled else 0)
    updates = [
        c
        for _, b in requests
        for c in b.get("chunks", [])
        if c["type"] == "task_update"
    ]
    if enabled:
        assert [u["status"] for u in updates] == [
            "in_progress",
            "complete" if outcome == "success" else "error",
        ]
    if outcome == "direct_rejected":
        assert calls == 1
        results = [m for m in runner.run_context.messages if m.role == "tool"]
        assert len(results) == 1
        assert "Direct tool delivery failed or is unconfirmed" in str(
            results[0].content
        )
        assert not any(b.get("markdown_text") == "Final" for _, b in requests)
    else:
        assert any(b.get("markdown_text") == "Final" for _, b in requests)
    assert thread_event.event._stream is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [
        "rejected",
        "missing_scope",
        "transport",
        "start_lost",
        "append_lost",
        "stop_lost",
    ],
)
async def test_task_card_failure_does_not_suppress_answer(
    thread_event, monkeypatch, failure
):
    progress_logger = Mock()
    monkeypatch.setattr(
        "astrbot_plugin_better_slack.src.slack_task_cards.logger", progress_logger
    )
    requests, failed = [], False

    async def api(method, **kwargs):
        nonlocal failed
        body = kwargs["json"]
        requests.append((method, body))
        targeted = (
            (
                body.get("task_display_mode")
                and failure in {"rejected", "missing_scope", "transport", "start_lost"}
            )
            or (
                "chunks" in body
                and method == "chat.appendStream"
                and failure == "append_lost"
            )
            or (
                method == "chat.stopStream"
                and body["ts"] == "1"
                and failure == "stop_lost"
            )
        )
        if targeted and not failed:
            failed = True
            if failure == "transport":
                raise ConnectionError("private-response")
            if failure in {"rejected", "missing_scope"}:
                raise SlackApiError(
                    "private-response",
                    {
                        "error": "invalid_arguments"
                        if failure == "rejected"
                        else "missing_scope"
                    },
                )
            raise TimeoutError("private-response")
        return {"ok": True, "ts": body.get("ts", str(len(requests)))}

    thread_event.api.side_effect = api

    async def chunks():
        yield MessageChain([Json(data={"id": "t1", "name": "probe"})], type="tool_call")
        yield MessageChain(
            [Json(data={"id": "t1", "is_error": False})], type="tool_call_result"
        )
        yield MessageChain([Plain("Final")])

    await thread_event.event.send_streaming(chunks())
    assert any(b.get("markdown_text") == "Final" for _, b in requests)
    if failure == "rejected":
        assert any(
            b.get("text") == "AstrBot 工具进度\n• probe：进行中" for _, b in requests
        )
    if failure == "append_lost":
        updates = [
            c
            for _, b in requests
            for c in b.get("chunks", [])
            if c["type"] == "task_update"
        ]
        assert updates[-1]["status"] == "error" and updates[-1]["title"].endswith(
            "（状态未确认）"
        )
    assert "private-response" not in str(progress_logger.mock_calls)
    assert thread_event.event._stream is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "mode", ["timeout", "ratelimited", "renew_success", "renew_rejected"]
)
async def test_task_card_timeout_rate_limit_and_renewal(
    thread_event, monkeypatch, mode
):
    monkeypatch.setattr(
        "astrbot_plugin_better_slack.src.slack_task_cards._PROGRESS_REQUEST_TIMEOUT",
        0.05,
    )
    monkeypatch.setattr(
        "astrbot_plugin_better_slack.src.slack_task_cards.time",
        SimpleNamespace(monotonic=lambda: thread_event.clock.now),
    )
    requests, starts = [], []

    async def api(method, **kwargs):
        body = kwargs["json"]
        requests.append((method, body))
        if body.get("task_display_mode") == "plan":
            starts.append(body)
            if mode == "timeout":
                await asyncio.Event().wait()
            if mode == "ratelimited":
                raise SlackApiError("limited", {"error": "ratelimited"})
            if mode == "renew_rejected" and len(starts) == 2:
                raise SlackApiError("no", {"error": "invalid_arguments"})
            return {"ok": True, "ts": f"card-{len(starts)}"}
        if (
            mode.startswith("renew_")
            and method == "chat.appendStream"
            and body["ts"] == "card-1"
            and body["chunks"][0]["status"] == "error"
        ):
            raise SlackApiError("expired", {"error": "message_not_in_streaming_state"})
        return {"ok": True, "ts": body.get("ts", "answer")}

    thread_event.api.side_effect = api

    async def chunks():
        for tid in ("first", "second"):
            yield MessageChain([Json(data={"id": tid, "name": tid})], type="tool_call")
            yield MessageChain(
                [Json(data={"id": tid, "is_error": tid == "second"})],
                type="tool_call_result",
            )
        yield MessageChain([Plain("Final")])

    await asyncio.wait_for(
        _send_through_respond(thread_event.event, chunks()), timeout=3
    )
    assert any(b.get("markdown_text") == "Final" for _, b in requests)
    if mode in {"timeout", "ratelimited"}:
        assert len(starts) == 1
    elif mode == "renew_success":
        assert len(starts) == 2
        assert [(t["id"], t["status"]) for t in starts[1]["chunks"][1:]] == [
            ("first", "complete"),
            ("second", "error"),
        ]
        assert any(m == "chat.stopStream" and b["ts"] == "card-2" for m, b in requests)
    else:
        assert any(
            b.get("text", "").startswith("AstrBot 工具进度") for _, b in requests
        )
    assert thread_event.event._stream is None


@pytest.mark.asyncio
async def test_text_fallback_compacts_lists_titles_and_closes_pending(thread_event):
    progress = []

    async def api(method, **kwargs):
        body = kwargs["json"]
        if body.get("task_display_mode") == "plan":
            raise SlackApiError("cards unavailable", {"error": "invalid_arguments"})
        if body.get("text", "").startswith("AstrBot 工具进度"):
            progress.append((method, body["text"]))
            return {"ok": True, "ts": "progress"}
        return {"ok": True, "ts": body.get("ts", "answer")}

    thread_event.api.side_effect = api

    async def chunks():
        for i in range(1, 10):
            name = " \n\t" if i == 1 else ("x" * 130 if i == 9 else f"tool_{i}")
            yield MessageChain(
                [Json(data={"id": str(i), "name": name})], type="tool_call"
            )
            if i != 9:
                yield MessageChain(
                    [Json(data={"id": str(i), "is_error": i == 2})],
                    type="tool_call_result",
                )
        yield MessageChain([], type="aborted")

    await _send_through_respond(thread_event.event, chunks())
    assert [m for m, _ in progress].count("chat.postMessage") == 1
    final = progress[-1][1].splitlines()
    assert final[0] == "AstrBot 工具进度"
    assert final[1] == "较早 1 项：已完成 1"
    assert final[2] == "• tool_2：失败"
    assert final[-1] == "• " + "x" * 117 + "...：状态未确认"
    assert thread_event.event._stream is None


@pytest.mark.asyncio
async def test_cancelled_task_card_and_platform_override(thread_event):
    async def chunks():
        yield MessageChain([Json(data={"id": "t1", "name": "probe"})], type="tool_call")
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        await thread_event.event.send_streaming(chunks())
    updates = [
        c
        for call in thread_event.api.await_args_list
        for c in call.kwargs["json"].get("chunks", [])
        if c["type"] == "task_update"
    ]
    assert [u["status"] for u in updates] == ["in_progress", "error"]
    assert thread_event.api.await_args_list[-1].args[0] == "chat.stopStream"

    update_settings({"native_task_cards": False, "reply_mode": "follow"})
    adapter = SlackAdapter(
        {
            "id": "slack",
            "bot_token": "test",
            "app_token": "test",
            "slack_native_task_cards": True,
        },
        {},
        asyncio.Queue(),
    )
    thread_event.event.message_obj.message_str = "probe"
    thread_event.event.message_obj.session_id = "C123"
    assert (
        adapter.create_event(thread_event.event.message_obj).native_task_cards is True
    )
    thread_event.event.message_obj.raw_message.pop("thread_ts")
    assert (
        adapter.create_event(thread_event.event.message_obj).native_task_cards is False
    )


@pytest.mark.asyncio
async def test_consecutive_tool_calls_share_a_row_and_retain_failures(thread_event):
    async def chunks():
        for i in range(3):
            yield MessageChain(
                [
                    Json(
                        data={
                            "id": str(i),
                            "name": "astrbot_file_read_tool",
                            "at": i * 2,
                        }
                    )
                ],
                type="tool_call",
            )
            yield MessageChain(
                [Json(data={"id": str(i), "is_error": i == 1, "at": i * 2 + 1})],
                type="tool_call_result",
            )

    await thread_event.event.send_streaming(chunks())
    updates = [
        chunk
        for call in thread_event.api.await_args_list
        for chunk in call.kwargs["json"].get("chunks", [])
    ]
    rows = {c["id"]: c for c in updates if c["type"] == "task_update"}
    assert len(rows) == 2 and rows["0"]["status"] == "error"
    assert rows["0"]["title"] == "读取文件 ×2 · 2.0s"
    assert rows["2"]["status"] == "complete"
    assert updates[-1]["title"] == "AstrBot 工具进度 · 3/3 · 5.0s · 1 项失败"
