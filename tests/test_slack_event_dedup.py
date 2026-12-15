import asyncio
import hashlib
import hmac
import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from astrbot.api.event import AstrMessageEvent
from astrbot.api.message_components import Plain
from astrbot.core.message.message_event_result import MessageEventResult
from astrbot.core.pipeline.respond.stage import RespondStage
from astrbot.core.platform.sources.slack.client import (
    SlackSocketClient,
    SlackWebhookClient,
)
from astrbot.core.platform.sources.slack.slack_adapter import SlackAdapter
from slack_sdk.socket_mode.request import SocketModeRequest


@pytest.fixture(params=["webhook", "socket"])
def ingress(request, monkeypatch):
    queue = asyncio.Queue()
    adapter = SlackAdapter(
        {"id": "slack-test", "bot_token": "test", "app_token": "test"}, {}, queue
    )
    adapter.web_client.users_info = AsyncMock(return_value={"user": {"name": "Tester"}})
    adapter.web_client.conversations_info = AsyncMock(
        return_value={"channel": {"is_im": False}}
    )
    adapter.web_client.api_call = AsyncMock(return_value={"ok": True, "ts": "2"})
    clock = SimpleNamespace(now=0.0)
    monkeypatch.setattr(
        "astrbot_plugin_better_slack.src.slack_patch.time",
        SimpleNamespace(monotonic=lambda: clock.now, time=lambda: 1.0),
    )
    monkeypatch.setattr(AstrMessageEvent, "send", AsyncMock())
    monkeypatch.setattr(
        "astrbot.core.pipeline.respond.stage.call_event_hook",
        AsyncMock(return_value=False),
    )
    webhook = SlackWebhookClient(
        adapter.web_client, "secret", event_handler=adapter._handle_webhook_event
    )
    socket = SlackSocketClient(
        adapter.web_client, "token", adapter._handle_socket_event
    )
    socket.socket_client = SimpleNamespace(send_socket_mode_response=AsyncMock())

    async def deliver(event_id="Ev1", valid=True):
        payload = {
            "type": "event_callback",
            "token": "private-webhook-token",
            "event_id": event_id,
            "event": {
                "type": "message",
                "user": "U1",
                "channel": "C1",
                "ts": "1.0",
                "text": "hi",
            },
        }
        if request.param == "socket":
            await socket._handle_events(
                None,
                SocketModeRequest(
                    type="events_api", envelope_id="env", payload=payload
                ),
            )
            return 200
        body = json.dumps(payload).encode()
        timestamp = "1700000000"
        sig = (
            "v0="
            + hmac.new(
                b"secret", b"v0:" + timestamp.encode() + b":" + body, hashlib.sha256
            ).hexdigest()
        )
        req = SimpleNamespace(
            get_data=AsyncMock(return_value=body),
            headers={
                "X-Slack-Request-Timestamp": timestamp,
                "X-Slack-Signature": sig if valid else "bad",
            },
        )
        return (await webhook.handle_callback(req)).status_code

    return SimpleNamespace(
        adapter=adapter,
        queue=queue,
        clock=clock,
        deliver=deliver,
        socket=socket,
        mode=request.param,
    )


@pytest.mark.asyncio
async def test_concurrent_and_completed_retries_send_only_one_reply(ingress, caplog):
    caplog.set_level(logging.INFO, logger="astrbot")
    entered, release = asyncio.Event(), asyncio.Event()

    async def users_info(**kwargs):
        entered.set()
        await release.wait()
        return {"user": {"name": "Tester"}}

    ingress.adapter.web_client.users_info.side_effect = users_info
    if ingress.mode == "webhook":
        assert await ingress.deliver(valid=False) == 400
    first = asyncio.create_task(ingress.deliver())
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        ingress.clock.now = 601
        assert await ingress.deliver() == (503 if ingress.mode == "webhook" else 200)
    finally:
        release.set()
        await first
    assert await ingress.deliver() == 200 and ingress.queue.qsize() == 1
    if ingress.mode == "webhook":
        assert "Slack request signature verification failed" in caplog.text
        assert "private-webhook-token" not in caplog.text
    event = ingress.queue.get_nowait()
    event.set_result(MessageEventResult(chain=[Plain("Only reply")]))
    stage = RespondStage()
    stage.platform_settings, stage.enable_seg = {}, False
    await stage.process(event)
    ingress.adapter.web_client.api_call.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["conversion", "queue", "cancel"])
async def test_failed_ingress_remains_retryable(ingress, monkeypatch, failure):
    if failure == "queue":
        monkeypatch.setattr(
            ingress.queue,
            "put_nowait",
            lambda e: (_ for _ in ()).throw(asyncio.QueueFull()),
        )
    else:
        orig = ingress.adapter.convert_message
        err = asyncio.CancelledError() if failure == "cancel" else RuntimeError("boom")
        ingress.adapter.convert_message = AsyncMock(side_effect=err)
    if failure == "cancel":
        with pytest.raises(asyncio.CancelledError):
            await ingress.deliver()
    else:
        status = await ingress.deliver()
        if ingress.mode == "webhook":
            assert status == 500
    assert ingress.queue.empty()
    monkeypatch.undo()
    if failure != "queue":
        ingress.adapter.convert_message = orig
    assert await ingress.deliver() == 200 and await ingress.deliver() == 200
    assert ingress.queue.qsize() == 1


@pytest.mark.asyncio
async def test_distinct_missing_expired_and_capped_ids(ingress):
    for eid in ("Ev1", "Ev2", None, None):
        assert await ingress.deliver(eid) == 200
    assert ingress.queue.qsize() == 4
    ingress.clock.now = 600
    assert await ingress.deliver("Ev1") == 200 and ingress.queue.qsize() == 5
    for i in range(9_999):
        ingress.adapter._seen_event_ids[f"c-{i}"] = 600
    assert await ingress.deliver("latest") == 200
    assert len(ingress.adapter._seen_event_ids) == 10_000


@pytest.mark.asyncio
@pytest.mark.parametrize("ingress", ["webhook"], indirect=True)
@pytest.mark.parametrize("failure", ["conversion", "cancel"])
async def test_pending_retry_then_original_failure_still_sends_once(ingress, failure):
    entered, release = asyncio.Event(), asyncio.Event()
    orig = ingress.adapter.convert_message

    async def convert(*args, **kwargs):
        entered.set()
        await release.wait()
        raise RuntimeError("boom")

    ingress.adapter.convert_message = convert
    first = asyncio.create_task(ingress.deliver())
    try:
        await asyncio.wait_for(entered.wait(), timeout=2)
        assert await ingress.deliver() == 503 and ingress.queue.empty()
    finally:
        if failure == "cancel":
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
        else:
            release.set()
            assert await first == 500
        ingress.adapter.convert_message = orig
    assert await ingress.deliver() == 200 and await ingress.deliver() == 200
    assert ingress.queue.qsize() == 1
