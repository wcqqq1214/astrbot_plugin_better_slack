"""Verify plugin hot-install, adapter rebinding, reload, and clean uninstall."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from astrbot.api.event import MessageChain
from astrbot.api.message_components import Plain
from astrbot.api.platform import AstrBotMessage, MessageMember, MessageType
from astrbot.core.platform.sources.slack import client as slack_client
from astrbot.core.platform.sources.slack.client import (
    SlackSocketClient,
    SlackWebhookClient,
)
from astrbot.core.platform.sources.slack.slack_adapter import SlackAdapter
from astrbot_plugin_better_slack.main import BetterSlackPlugin
from astrbot_plugin_better_slack.src import runtime


@pytest.mark.asyncio
async def test_hot_install_rebinds_running_adapter_and_uninstall_restores():
    runtime.terminate()
    original_logger = slack_client.logger

    queue = asyncio.Queue()
    adapter = SlackAdapter(
        {"id": "slack-hot", "bot_token": "test", "app_token": "test"}, {}, queue
    )
    adapter.web_client.api_call = AsyncMock(return_value={"ok": True, "ts": "1.0"})
    adapter.webhook_client = SlackWebhookClient(
        adapter.web_client, "secret", event_handler=adapter._handle_webhook_event
    )
    adapter.socket_client = SlackSocketClient(
        adapter.web_client, "token", adapter._handle_socket_event
    )
    assert adapter.meta().support_streaming_message is False

    # Before plugin loads, legacy Slack sends plain text instead of markdown_text.
    msg = AstrBotMessage()
    msg.type = MessageType.GROUP_MESSAGE
    msg.group_id = "C123"
    msg.session_id = "C123"
    msg.message_str = "hello"
    msg.sender = MessageMember(user_id="U123", nickname="Tester")
    msg.raw_message = {"channel": "C123", "team": "T123", "thread_ts": "0.1"}
    legacy_event = adapter.create_event(msg)
    await legacy_event.send(MessageChain([Plain("- item")]))
    assert "markdown_text" not in adapter.web_client.api_call.await_args.kwargs["json"]
    adapter.web_client.api_call.reset_mock()

    # Load & initialize plugin: running adapter upgrades immediately.
    ctx = SimpleNamespace(platform_manager=SimpleNamespace(platform_insts=[adapter]))
    plugin = BetterSlackPlugin(
        ctx,
        config={
            "enable_progressive_streaming": True,
            "native_task_cards": True,
            "enable_event_dedup": True,
            "enable_structured_tool_errors": True,
        },
    )
    await plugin.initialize()
    assert adapter.meta().support_streaming_message is True
    assert (
        adapter.webhook_client.event_handler.__func__
        is SlackAdapter._handle_webhook_event
    )
    assert (
        adapter.socket_client.event_handler.__func__
        is SlackAdapter._handle_socket_event
    )

    enhanced_event = adapter.create_event(msg)
    assert enhanced_event.native_task_cards is True
    await enhanced_event.send(MessageChain([Plain("- item")]))
    assert (
        adapter.web_client.api_call.await_args.kwargs["json"]["markdown_text"]
        == "- item"
    )
    adapter.web_client.api_call.reset_mock()

    # Reload idempotency: configuring a second generation keeps hooks active once.
    plugin2 = BetterSlackPlugin(ctx, config={"enable_progressive_streaming": True})
    await plugin2.initialize()
    assert adapter.meta().support_streaming_message is True

    # Terminate restores upstream behavior cleanly.
    await plugin2.terminate()
    assert slack_client.logger is original_logger
    assert adapter.meta().support_streaming_message is False
    reverted_event = adapter.create_event(msg)
    assert getattr(reverted_event, "native_task_cards", False) is False
    await reverted_event.send(MessageChain([Plain("- item")]))
    assert "markdown_text" not in adapter.web_client.api_call.await_args.kwargs["json"]
