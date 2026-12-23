import re
from copy import deepcopy
from functools import partial
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiohttp import ServerDisconnectedError
from astrbot.api.event import AstrMessageEvent, MessageChain
from astrbot.api.message_components import At, Image, Plain, Reply
from astrbot.api.platform import (
    AstrBotMessage,
    MessageMember,
    MessageType,
    Platform,
    PlatformMetadata,
)
from astrbot.core.config.default import DEFAULT_CONFIG
from astrbot.core.message.message_event_result import MessageEventResult
from astrbot.core.pipeline.respond.stage import RespondStage
from astrbot.core.pipeline.result_decorate.stage import ResultDecorateStage
from astrbot.core.platform.astr_message_event import MessageSesion
from astrbot.core.platform.sources.slack.slack_adapter import SlackAdapter
from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent
from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient
from slack_sdk.web.async_slack_response import AsyncSlackResponse


@pytest.fixture
def slack_event(monkeypatch):
    monkeypatch.setattr(AstrMessageEvent, "send", AsyncMock())
    monkeypatch.setattr(AstrMessageEvent, "send_streaming", AsyncMock())
    monkeypatch.setattr(
        "astrbot.core.platform.astr_message_event.Metric.upload", AsyncMock()
    )
    monkeypatch.setattr(Platform, "send_by_session", AsyncMock())
    message = AstrBotMessage()
    message.type = MessageType.GROUP_MESSAGE
    message.group_id = "C123"
    message.sender = MessageMember(user_id="U123", nickname="Tester")
    message.message = []
    client = AsyncWebClient(token="xoxb-test")
    client.api_call = AsyncMock(return_value={"ok": True, "ts": "1.0"})
    return SlackMessageEvent(
        "test",
        message,
        PlatformMetadata(name="slack", id="slack", description="Slack"),
        "C123",
        client,
    )


@pytest.fixture(params=["event", "session"])
def slack_sender(request, slack_event):
    if request.param == "event":
        return slack_event.send
    adapter = object.__new__(SlackAdapter)
    adapter.web_client = slack_event.web_client
    session = MessageSesion(
        platform_name="slack",
        message_type=MessageType.GROUP_MESSAGE,
        session_id="C123",
    )
    return partial(adapter.send_by_session, session)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("quoted", "mentioned"),
    [(False, False), (True, True)],
    ids=["plain", "quoted-mention"],
)
async def test_slack_reply_preserves_markdown(
    slack_event, slack_sender, quoted, mentioned
):
    content = (
        "- **First**\n  - Child\n    - `Grandchild`\n"
        "- [Second](https://example.com)\n\nFollowing paragraph.\n\n"
        "1. First\n2. Second\n   1. Child\n3. Third"
    )
    split = content.index("\n") + 1
    chain = [Plain(content[:split]), Plain(content[split:])]
    if mentioned:
        chain[0].text = "\n" + chain[0].text
        chain.insert(0, At(qq="U456"))
        content = "<@U456>\n" + content
    if quoted:
        chain.insert(0, Reply(id="1.0"))
    await slack_sender(MessageChain(chain))
    slack_event.web_client.api_call.assert_awaited_once_with(
        "chat.postMessage", json={"channel": "C123", "markdown_text": content}
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("length", [12_000, 12_001])
async def test_slack_markdown_and_mixed_length_limits(slack_event, length):
    prefix = "<@U456>"
    body = "\n\n" + "a" * (length - len(prefix) - 2)
    text = prefix + body
    await slack_event.send(MessageChain([At(qq="U456"), Plain(body)]))
    payloads = [
        c.kwargs["json"] for c in slack_event.web_client.api_call.await_args_list
    ]
    assert len(payloads) == (1 if length == 12_000 else 2)
    assert all(len(p["markdown_text"]) <= 12_000 for p in payloads)
    assert "".join(p["markdown_text"] for p in payloads) == text

    slack_event.web_client.api_call.reset_mock()
    before, after = "a" * 6_000, "b" * (length - 6_000)
    await slack_event.send(
        MessageChain(
            [Plain(before), Image.fromURL("https://example.com/i.png"), Plain(after)]
        )
    )
    mixed = [c.kwargs["json"] for c in slack_event.web_client.api_call.await_args_list]
    assert len(mixed) == (1 if length == 12_000 else 3)


@pytest.mark.asyncio
async def test_long_code_reply_keeps_fences_and_image_order(slack_event, slack_sender):
    code = "    print('缩进')\n" * 1800
    before = "说明。\n\n" * 1800 + "```python\n" + code + "```\n\n"
    await slack_sender(
        MessageChain(
            [Plain(before), Image.fromURL("https://example.com/i.png"), Plain("After.")]
        )
    )
    payloads = [
        c.kwargs["json"] for c in slack_event.web_client.api_call.await_args_list
    ]
    assert payloads[-2]["blocks"][0]["type"] == "image"
    assert payloads[-1]["markdown_text"] == "After."
    chunks = [p["markdown_text"] for p in payloads[:-2]]
    assert all(len(part) <= 12_000 for part in chunks)
    assert (
        "".join(re.findall(r"```python\n(.*?)```", "\n".join(chunks), re.DOTALL))
        == code
    )


@pytest.mark.asyncio
async def test_slack_empty_and_no_text_fallback(slack_event, slack_sender, monkeypatch):
    await slack_event.send(MessageChain([Reply(id="1.0"), Plain(" \n\t")]))
    slack_event.web_client.api_call.assert_not_awaited()

    client = slack_event.web_client
    client.api_call.side_effect = [
        {"ok": True, "ts": "1.0"},
        SlackApiError("Empty rendered Markdown", {"error": "no_text"}),
        {"ok": True, "ts": "2.0"},
    ]
    content = "a" * 12_000
    await slack_sender(MessageChain([Plain(content + "#")]))
    assert [c.kwargs["json"] for c in client.api_call.await_args_list] == [
        {"channel": "C123", "markdown_text": content},
        {"channel": "C123", "markdown_text": "#"},
        {"channel": "C123", "text": "#", "mrkdwn": False},
    ]

    # Non-fallback / unknown delivery errors must not resend.
    for err in (
        SlackApiError("Send failed", {"ok": False, "error": "invalid_auth"}),
        TimeoutError("timed out"),
        ServerDisconnectedError("lost response"),
    ):
        client.api_call.reset_mock()
        client.api_call.side_effect = err
        with pytest.raises(type(err)):
            await slack_event.send(
                MessageChain(
                    [Plain("- First"), Image.fromURL("https://example.com/i.png")]
                )
            )
        client.api_call.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("with_mention", [False, True])
async def test_slack_mixed_image_and_block_fallbacks(
    slack_event, tmp_path, monkeypatch, with_mention
):
    client = slack_event.web_client
    path = tmp_path / "image.png"
    path.write_bytes(b"test image")
    client.files_upload_v2 = AsyncMock(
        return_value={
            "ok": True,
            "files": [{"url_private": "https://slack.test/i.png"}],
        }
    )
    chain = [Image.fromURL("https://example.com/i.png")]
    if with_mention:
        chain.insert(0, At(qq="U456"))
    await slack_event.send(MessageChain(chain))
    assert [b["type"] for b in client.api_call.await_args.kwargs["json"]["blocks"]] == (
        ["markdown", "image"] if with_mention else ["image"]
    )

    client.api_call.reset_mock()
    client.api_call.side_effect = [
        SlackApiError("Rejected Markdown", {"ok": False, "error": "invalid_blocks"}),
        SlackApiError(
            "Rejected blocks", {"ok": False, "error": "invalid_blocks_format"}
        ),
        {"ok": True},
    ]
    await slack_event.send(
        MessageChain(
            [
                At(qq="U456"),
                Plain("Before."),
                Image.fromFileSystem(str(path)),
                Plain("After."),
            ]
        )
    )
    client.files_upload_v2.assert_awaited_once()
    native, legacy, fallback = [
        c.kwargs["json"] for c in client.api_call.await_args_list
    ]
    assert [b["type"] for b in native["blocks"]] == ["markdown", "image", "markdown"]
    assert [b["type"] for b in legacy["blocks"]] == ["section", "image", "section"]
    assert native["blocks"][1] == legacy["blocks"][1]
    assert fallback == {"channel": "C123", "text": "<@U456>Before. [图片] After."}


@pytest.mark.asyncio
async def test_slack_rate_limit_retries_once_and_pipeline_mention(
    slack_event, monkeypatch
):
    client = slack_event.web_client
    resp = AsyncSlackResponse(
        client=client,
        http_verb="POST",
        api_url="test",
        req_args={},
        data={"ok": False, "error": "ratelimited"},
        headers={"Retry-After": "2"},
        status_code=429,
    )
    client.api_call.side_effect = [SlackApiError("Rate limited", resp), {"ok": True}]
    sleep = AsyncMock()
    monkeypatch.setattr(
        "astrbot_plugin_better_slack.src.slack_stream.asyncio.sleep", sleep
    )
    await slack_event.send(
        MessageChain([Plain("Hi"), Image.fromURL("https://example.com/i.png")])
    )
    sleep.assert_awaited_once_with(2.0)
    assert client.api_call.await_args_list[0] == client.api_call.await_args_list[1]

    client.api_call.reset_mock()
    client.api_call.side_effect = None
    client.api_call.return_value = {"ok": True, "ts": "1.0"}
    config = deepcopy(DEFAULT_CONFIG)
    config["platform_settings"].update(
        reply_with_mention=True, reply_with_quote=True, reply_prefix=""
    )
    config["platform_settings"]["segmented_reply"]["enable"] = False
    config["t2i"] = False
    config["provider_tts_settings"]["enable"] = False
    config["content_safety"]["also_use_in_response"] = False
    ctx = SimpleNamespace(
        astrbot_config=config,
        plugin_manager=SimpleNamespace(
            context=SimpleNamespace(
                get_using_tts_provider_async=AsyncMock(return_value=None),
                get_config=lambda **_: config,
            )
        ),
    )
    monkeypatch.setattr(
        "astrbot.core.pipeline.result_decorate.stage.star_handlers_registry.get_handlers_by_event_type",
        lambda *a, **k: [],
    )
    monkeypatch.setattr(
        "astrbot.core.pipeline.respond.stage.call_event_hook",
        AsyncMock(return_value=False),
    )
    slack_event.message_obj.message_id = "1.0"
    slack_event.set_result(MessageEventResult(chain=[Plain("- First\n  - Child")]))
    decorate = ResultDecorateStage()
    await decorate.initialize(ctx)
    async for _ in decorate.process(slack_event):
        pass
    respond = RespondStage()
    respond.platform_settings = {}
    respond.enable_seg = False
    await respond.process(slack_event)
    assert respond.enable_seg is False
    assert client.api_call.await_args.kwargs["json"] == {
        "channel": "C123",
        "markdown_text": "<@U123>\n- First\n  - Child",
    }
