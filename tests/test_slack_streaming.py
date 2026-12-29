import asyncio
import re
import time
import wave
from copy import copy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from astrbot.api.event import AstrMessageEvent, MessageChain
from astrbot.api.message_components import At, Image, Plain, Record, Reply
from astrbot.api.platform import (
    AstrBotMessage,
    MessageMember,
    MessageType,
    PlatformMetadata,
)
from astrbot.core import agent_output
from astrbot.core.agent.events import TextDelta, TurnResult
from astrbot.core.agent.runtime import AgentSession
from astrbot.core.message.message_event_result import (
    MessageEventResult,
    ResultContentType,
)
from astrbot.core.pipeline.respond.stage import RespondStage
from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient
from slack_sdk.web.async_slack_response import AsyncSlackResponse


@pytest.fixture(params=[False, True], ids=["channel-edit", "thread-native"])
def stream(request, monkeypatch):
    message = AstrBotMessage()
    message.type = MessageType.GROUP_MESSAGE
    message.group_id = "C123"
    message.sender = MessageMember(user_id="U123", nickname="Tester")
    message.raw_message = {"channel": "C123", "team": "T123"}
    if request.param:
        message.raw_message["thread_ts"] = "0.1"
    client = AsyncWebClient(token="xoxb-test")
    client.api_call = AsyncMock(return_value={"ok": True, "ts": "1.0"})
    event = SlackMessageEvent(
        "test",
        message,
        PlatformMetadata(name="slack", id="slack", description="Slack"),
        "C123",
        client,
    )
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr(
        "astrbot_plugin_better_slack.src.slack_stream.time",
        SimpleNamespace(monotonic=lambda: clock.now),
    )
    monkeypatch.setattr(AstrMessageEvent, "send", AsyncMock())
    monkeypatch.setattr(
        "astrbot.core.platform.astr_message_event.Metric.upload", AsyncMock()
    )
    monkeypatch.setattr(
        "astrbot.core.pipeline.respond.stage.call_event_hook",
        AsyncMock(return_value=False),
    )
    return SimpleNamespace(
        event=event, api=client.api_call, clock=clock, native=request.param
    )


async def _run_respond(event, chunks, config=None):
    event.set_result(
        MessageEventResult(
            result_content_type=ResultContentType.STREAMING_RESULT,
            async_stream=chunks,
        )
    )
    stage = RespondStage()
    stage.config = config or {}
    await stage.process(event)


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["realtime_segmenting", "buffer"])
async def test_progressive_lists_through_respond_stage(stream, strategy):
    parts = ["- 父项。\n", "  - 子项！", "\n\n1. 准备\n2. 完成"]

    async def chunks():
        yield MessageChain([Reply(id="0.1"), Plain(parts[0])])
        assert stream.api.await_count == 1
        yield MessageChain([Plain(parts[1])])
        assert stream.api.await_count == 1  # Throttled until clock advances.
        stream.clock.now = 2.0
        yield MessageChain([Plain(parts[2]), At(qq="U456")])

    await _run_respond(
        stream.event,
        chunks(),
        {"provider_settings": {"unsupported_streaming_strategy": strategy}},
    )
    calls = stream.api.await_args_list
    if stream.native:
        assert [c.args[0] for c in calls] == [
            "chat.startStream",
            "chat.appendStream",
            "chat.appendStream",
            "chat.stopStream",
        ]
        assert (
            "".join(c.kwargs["json"].get("markdown_text", "") for c in calls)
            == "".join(parts) + "<@U456>"
        )
    else:
        assert [c.args[0] for c in calls] == [
            "chat.postMessage",
            "chat.update",
            "chat.update",
        ]
        assert calls[-1].kwargs["json"]["markdown_text"] == "".join(parts) + "<@U456>"


@pytest.mark.asyncio
@pytest.mark.parametrize("complete_heading", [True, False])
async def test_empty_markdown_prefix_and_size_boundary(stream, complete_heading):
    accepted = []

    async def api(method, **kwargs):
        body = kwargs["json"]
        if body.get("markdown_text") == "#":
            raise SlackApiError("Empty rendered Markdown", {"error": "no_text"})
        if "markdown_text" in body or "text" in body:
            accepted.append(body)
        return {"ok": True, "ts": "1.0"}

    stream.api.side_effect = api
    content = "# Heading\n\n- Parent\n  - Child"

    async def chunks():
        yield MessageChain([Plain("#")])
        if complete_heading:
            yield MessageChain([Plain(content[1:])])

    await _run_respond(stream.event, chunks())
    assert len(accepted) == 1
    if complete_heading:
        assert accepted[0]["markdown_text"] == content
    else:
        assert accepted[0]["text"] == "#" and accepted[0]["mrkdwn"] is False
    assert stream.event._stream is None


@pytest.mark.asyncio
@pytest.mark.parametrize("already_visible", [False, True])
async def test_no_text_at_size_boundary_falls_back_in_place(stream, already_visible):
    messages, attempts = {}, []
    content = "a" * 12_000

    async def api(method, **kwargs):
        body = kwargs["json"]
        attempts.append((method, body))
        text = body.get("markdown_text", body.get("text"))
        if text == "#" or body.get("markdown_text") == "#\n\n":
            raise SlackApiError("Rejected", {"error": "no_text"})
        ts = body.get("ts", str(len(messages) + 1))
        if method in {"chat.postMessage", "chat.startStream", "chat.update"}:
            messages[ts] = text
        elif method == "chat.appendStream":
            messages[ts] += text
        return {"ok": True, "ts": ts}

    stream.api.side_effect = api

    async def chunks():
        yield MessageChain([Plain("Before")])
        yield MessageChain([], type="break")
        yield MessageChain([Plain("#")])
        if already_visible:
            yield MessageChain([Plain("\n\na")])
            yield MessageChain([Plain(content[1:])])
        else:
            yield MessageChain([Plain("\n\n" + content)])

    await _run_respond(stream.event, chunks())
    assert list(messages.values()) == ["Before", "#\n\n", content]
    literal = [(m, b) for m, b in attempts if "text" in b]
    assert literal[0][0] == ("chat.update" if already_visible else "chat.postMessage")
    assert stream.event._stream is None


@pytest.mark.asyncio
async def test_media_tool_boundaries_reasoning_and_dm_audio(stream, tmp_path):
    async def chunks():
        yield MessageChain([Reply(id="0.1"), Plain(" \n")])
        yield MessageChain([Plain("Encoded audio")], type="audio_chunk")
        assert stream.api.await_count == 0
        yield MessageChain([Plain("Reasoning")], type="reasoning")
        yield MessageChain([Plain("Before")])
        yield MessageChain([Image.fromURL("https://example.com/i.png"), Plain("After")])
        yield MessageChain([], type="break")
        await stream.event.send(MessageChain([Plain("Tool")]))

    await stream.event.send_streaming(chunks(), use_fallback=True)
    posts = [
        c.kwargs["json"]
        for c in stream.api.await_args_list
        if c.args[0] in {"chat.postMessage", "chat.startStream"}
    ]
    assert [p.get("markdown_text", "image") for p in posts] == [
        "Reasoning",
        "Before",
        "image",
        "After",
        "Tool",
    ]

    # DM audio upload preserves channel and optional thread.
    stream.api.reset_mock()
    audio = tmp_path / "speech.wav"
    with wave.open(str(audio), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"\x00\x00" * 80)
    stream.event.message_obj.type = MessageType.FRIEND_MESSAGE
    stream.event.message_obj.raw_message["channel"] = "D123"
    upload = AsyncMock(return_value={"ok": True})
    stream.event.web_client.files_upload_v2 = upload
    await stream.event.send_streaming(
        iter([MessageChain([Record(file=str(audio), text="Speech")])])
        if False
        else _async_iter([MessageChain([Record(file=str(audio), text="Speech")])])
    )
    dest = {"channel": "D123", **({"thread_ts": "0.1"} if stream.native else {})}
    upload.assert_awaited_once_with(
        file=audio.read_bytes(), filename="speech.wav", **dest
    )


async def _async_iter(items):
    for item in items:
        yield item


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("stream", "failure"),
    [
        (False, "timeout"),
        (True, "ratelimited"),
        (True, "missing_scope"),
        (True, "append_timeout"),
        (True, "stop_timeout"),
    ],
    indirect=["stream"],
)
async def test_stream_failure_recovery_does_not_duplicate_text(
    stream, monkeypatch, failure
):
    sleep = AsyncMock()
    monkeypatch.setattr(
        "astrbot_plugin_better_slack.src.slack_stream.asyncio.sleep", sleep
    )
    failed = False

    async def api(method, **kwargs):
        nonlocal failed
        target = {
            "stop_timeout": "chat.stopStream",
            "append_timeout": "chat.appendStream",
        }.get(failure, "chat.startStream" if stream.native else "chat.postMessage")
        if failure == "stop_timeout" and method == "chat.stopStream" and failed:
            raise SlackApiError("Stopped", {"error": "message_not_in_streaming_state"})
        if method == target and not failed:
            failed = True
            if "timeout" in failure:
                raise TimeoutError("Unknown delivery outcome")
            resp = AsyncSlackResponse(
                client=stream.event.web_client,
                http_verb="POST",
                api_url="test",
                req_args={},
                data={"ok": False, "error": failure},
                headers={"Retry-After": "2"},
                status_code=429 if failure == "ratelimited" else 200,
            )
            raise SlackApiError("Rejected", resp)
        return {"ok": True, "ts": "1.0"}

    stream.api.side_effect = api

    async def chunks():
        yield MessageChain([Plain("- Parent\n")])
        yield MessageChain([Plain("  - Child")])

    if failure == "timeout":
        with pytest.raises(TimeoutError):
            await stream.event.send_streaming(chunks())
        assert stream.api.await_count == 1
        return
    await stream.event.send_streaming(chunks())
    methods = [c.args[0] for c in stream.api.await_args_list]
    if failure == "append_timeout":
        assert methods == [
            "chat.startStream",
            "chat.appendStream",
            "chat.stopStream",
            "chat.update",
        ]
        assert (
            stream.api.await_args_list[-1].kwargs["json"]["markdown_text"]
            == "- Parent\n  - Child"
        )
    elif failure == "stop_timeout":
        assert methods == [
            "chat.startStream",
            "chat.appendStream",
            "chat.stopStream",
            "chat.stopStream",
        ]
    elif failure == "missing_scope":
        assert methods == ["chat.startStream", "chat.postMessage", "chat.update"]
    else:
        sleep.assert_awaited_once_with(2.0)


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [True], indirect=True)
@pytest.mark.parametrize("failure", ["missing_scope", "invalid_thread_ts"])
async def test_native_capability_cache_scope(stream, failure):
    attempts = 0

    async def api(method, **kwargs):
        nonlocal attempts
        if method == "chat.startStream":
            attempts += 1
            if attempts == 1:
                raise SlackApiError("Rejected", {"error": failure})
        return {"ok": True, "ts": "1.0"}

    stream.api.side_effect = api
    await stream.event.send_streaming(_async_iter([MessageChain([Plain("Hi")])]))
    incoming = copy(stream.event.message_obj)
    incoming.raw_message = {"channel": "C456", "thread_ts": "0.2", "team": "T123"}
    next_event = SlackMessageEvent(
        "next", incoming, stream.event.platform_meta, "C456", stream.event.web_client
    )
    await next_event.send_streaming(_async_iter([MessageChain([Plain("Next")])]))
    assert attempts == (1 if failure == "missing_scope" else 2)

    next_event.web_client = AsyncWebClient(token="another-bot")
    next_event.web_client.api_call = stream.api
    await next_event.send_streaming(_async_iter([MessageChain([Plain("Bot2")])]))
    assert attempts == (2 if failure == "missing_scope" else 3)


@pytest.mark.asyncio
@pytest.mark.parametrize("ending", ["error", "cancel", "aborted"])
async def test_stream_closes_on_early_termination(stream, ending):
    async def chunks():
        yield MessageChain([Plain("Partial")])
        if ending == "aborted":
            yield MessageChain([], type="aborted")
            pytest.fail("Aborted generator was advanced")
        raise asyncio.CancelledError() if ending == "cancel" else RuntimeError("boom")

    if ending == "aborted":
        await stream.event.send_streaming(chunks())
    else:
        with pytest.raises(
            asyncio.CancelledError if ending == "cancel" else RuntimeError
        ):
            await stream.event.send_streaming(chunks())
    assert stream.event._stream is None
    assert [c.args[0] for c in stream.api.await_args_list] == (
        ["chat.startStream", "chat.stopStream"]
        if stream.native
        else ["chat.postMessage"]
    )


@pytest.mark.asyncio
async def test_paused_generation_flushes_and_oversized_preserves_fences(
    stream, monkeypatch
):
    monkeypatch.setattr("astrbot_plugin_better_slack.src.slack_stream.time", time)
    flushed = asyncio.Event()

    async def api(method, **kwargs):
        if method in {"chat.update", "chat.appendStream"}:
            flushed.set()
        return {"ok": True, "ts": "1.0"}

    stream.api.side_effect = api

    async def paused():
        yield MessageChain([Plain("- Parent\n")])
        yield MessageChain([Plain("  - Child")])
        await asyncio.wait_for(flushed.wait(), timeout=3)
        yield MessageChain([], type="break")
        yield MessageChain([Image.fromURL("https://example.com/i.png")])

    await stream.event.send_streaming(paused())
    assert stream.api.await_args.kwargs["json"]["blocks"][0]["type"] == "image"

    messages = {}

    async def track(method, **kwargs):
        body = kwargs["json"]
        ts = body.get("ts", str(len(messages) + 1))
        if method in {"chat.postMessage", "chat.startStream", "chat.update"}:
            assert len(body["markdown_text"]) <= 12_000
            messages[ts] = body["markdown_text"]
        elif method == "chat.appendStream":
            messages[ts] += body["markdown_text"]
        return {"ok": True, "ts": ts}

    stream.api.side_effect = track
    code = "    print('缩进')\n" * 3000
    text = "```python\n" + code + "```\n\nAfter code."

    async def oversized():
        for i in range(0, len(text), 4096):
            yield MessageChain([Plain(text[i : i + 4096])])

    await stream.event.send_streaming(oversized())
    assert len(messages) > 1
    assert all(p.count("```") == 2 for p in messages.values())
    assert (
        "".join(
            re.findall(r"```python\n(.*?)```", "\n".join(messages.values()), re.DOTALL)
        )
        == code
    )


@pytest.mark.asyncio
async def test_tool_direct_send_order_inflight_wait_and_failure_stop(
    stream, monkeypatch, chat_api
):
    messages = []

    async def api(method, **kwargs):
        body = kwargs["json"]
        if method in {"chat.postMessage", "chat.startStream"}:
            messages.append(body.get("markdown_text", "[image]"))
            ts = str(len(messages))
        else:
            ts = body["ts"]
            if method == "chat.update":
                messages[int(ts) - 1] = body["markdown_text"]
            elif method == "chat.appendStream":
                messages[int(ts) - 1] += body["markdown_text"]
        return {"ok": True, "ts": ts}

    stream.api.side_effect = api

    class ImageSession(AgentSession):
        async def execute_turn(self, turn):
            turn.emit(TextDelta(message_id="before", part_index=0, text="Before "))
            await stream.event.send(
                MessageChain(
                    [Image.fromURL("https://example.com/i.png")],
                    type="tool_direct_result",
                )
            )
            turn.emit(TextDelta(message_id="after", part_index=0, text="After"))
            return TurnResult()

        async def history(self):
            return []

    session = chat_api.session(ImageSession, "images", stream.event)
    turn = await session.run_turn(chat_api.input(stream.event))
    stream.event.bind_agent_turn(turn)
    try:
        await _run_respond(
            stream.event,
            agent_output.present_turn(
                turn,
                streaming=True,
                show_tool_use=False,
                **chat_api.options(stream.event),
            ),
            {
                "provider_settings": {
                    "unsupported_streaming_strategy": "realtime_segmenting"
                }
            },
        )
    finally:
        await session.close()
        stream.event.bind_agent_turn(None)
    assert messages == ["Before ", "[image]", "After"]

    # Direct send during timed flush waits for flush, and failed flush aborts stream.
    monkeypatch.setattr("astrbot_plugin_better_slack.src.slack_stream.time", time)
    updating, release = asyncio.Event(), asyncio.Event()

    async def blocking_api(method, **kwargs):
        if method in {"chat.update", "chat.appendStream"}:
            updating.set()
            await release.wait()
        return {"ok": True, "ts": "1"}

    stream.api.side_effect = blocking_api

    async def wait_chunks():
        yield MessageChain([Plain("Before")])
        yield MessageChain([Plain(" tool")])
        await updating.wait()
        await stream.event.send(
            MessageChain([Image.fromURL("https://example.com/i.png")])
        )
        yield MessageChain([Plain("After")])

    task = asyncio.create_task(stream.event.send_streaming(wait_chunks()))
    await asyncio.wait_for(updating.wait(), timeout=3)
    release.set()
    await asyncio.wait_for(task, timeout=3)
    assert stream.event._stream is None

    async def failing_api(method, **kwargs):
        if method in {"chat.update", "chat.appendStream"}:
            raise RuntimeError("Flush response lost")
        return {"ok": True, "ts": "1"}

    stream.api.side_effect = failing_api

    async def caught_chunks():
        yield MessageChain([Plain("Before")])
        yield MessageChain([Plain(" tool")])
        with pytest.raises(RuntimeError, match="Flush response lost"):
            await stream.event.send(
                MessageChain([Image.fromURL("https://example.com/i.png")])
            )
        yield MessageChain([Plain("After")])

    with pytest.raises(RuntimeError, match="Flush response lost"):
        await stream.event.send_streaming(caught_chunks())
    assert stream.event._stream is None


@pytest.mark.asyncio
async def test_native_streaming_uses_record_streaming_send_and_falls_back_on_legacy(
    stream, monkeypatch
):
    metric = AsyncMock()
    has_recorder = hasattr(AstrMessageEvent, "_record_streaming_send")
    fallback = AsyncMock(wraps=AstrMessageEvent.send_streaming)
    monkeypatch.setattr(
        "astrbot.core.platform.astr_message_event.Metric.upload", metric
    )
    monkeypatch.setattr(AstrMessageEvent, "send_streaming", fallback)

    await stream.event.send_streaming(_async_iter([MessageChain([Plain("Hi")])]))
    await asyncio.sleep(0)

    assert stream.event._has_send_oper is True
    metric.assert_awaited_once()
    if has_recorder:
        fallback.assert_not_awaited()
    else:
        fallback.assert_awaited_once()

    legacy_fallback = AsyncMock()
    monkeypatch.setattr(AstrMessageEvent, "_record_streaming_send", None, raising=False)
    monkeypatch.setattr(AstrMessageEvent, "send_streaming", legacy_fallback)

    await stream.event.send_streaming(_async_iter([MessageChain([Plain("Legacy")])]))

    legacy_fallback.assert_awaited_once()
