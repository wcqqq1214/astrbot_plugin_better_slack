"""Exercise thread scope and Slack actions through the actual adapter and runtime."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from astrbot.api.event import MessageChain
from astrbot.api.platform import MessageSession
from astrbot.core import agent_output
from astrbot.core.agent.events import TextDelta, TurnResult, TurnStatus
from astrbot.core.agent.runtime import AgentSession
from astrbot.core.config.default import DEFAULT_CONFIG
from astrbot.core.event_bus import EventBus
from astrbot.core.pipeline.waking_check.stage import WakingCheckStage
from astrbot.core.platform.sources.slack.slack_adapter import SlackAdapter
from astrbot.core.star.filter.permission import PermissionType, PermissionTypeFilter
from astrbot_plugin_better_slack.src.config_state import update_settings
from slack_sdk.socket_mode.request import SocketModeRequest


@pytest.fixture
def slack(monkeypatch):
    adapter = SlackAdapter(
        {"id": "work", "bot_token": "test", "app_token": "test"}, {}, asyncio.Queue()
    )
    adapter.bot_self_id = "UBOT"
    adapter.web_client.users_info = AsyncMock(return_value={"user": {"name": "Tester"}})
    adapter.web_client.conversations_info = AsyncMock(
        side_effect=lambda channel: {"channel": {"is_im": channel.startswith("D")}}
    )
    adapter.web_client.api_call = AsyncMock(return_value={"ok": True, "ts": "3.0"})
    monkeypatch.setattr("astrbot.core.utils.metrics.Metric.upload", AsyncMock())
    return adapter


async def incoming(adapter, **fields):
    payload = {
        "type": "message",
        "ts": "2.0",
        "channel": "C1",
        "team": "T1",
        "user": "U1",
        "text": "hello",
        **fields,
    }
    await adapter._handle_webhook_event({"event": payload})
    return adapter._event_queue.get_nowait()


async def thread_reply(adapter, thread_ts="1.0", **fields):
    event = await incoming(adapter, thread_ts=thread_ts, **fields)
    config = {**DEFAULT_CONFIG, "wake_prefix": ["/"]}
    context = SimpleNamespace(get_config=lambda umo: config)
    stage = WakingCheckStage()
    await stage.initialize(
        SimpleNamespace(
            astrbot_config=config,
            plugin_manager=SimpleNamespace(context=context),
            db_helper=None,
            astrbot_config_id="default",
        )
    )
    await stage.process(event)
    return event


@pytest.mark.asyncio
async def test_auto_thread_keeps_session_and_requires_actual_participation(
    slack, better_slack_plugin
):
    update_settings({"thread_sessions": True, "thread_followups": True})
    mention = {"channel": "C1", "ts": "1.0", "user": "U1", "text": "<@UBOT> hello"}
    for kind in ("message", "app_mention"):
        await slack._handle_webhook_event(
            {"event_id": "Ev-" + kind, "event": {"type": kind, **mention}}
        )
    root = slack._event_queue.get_nowait()
    assert slack._event_queue.empty()
    assert root.native_task_cards and "thread_ts" not in root.message_obj.raw_message
    await root.send(MessageChain().message("  "))
    assert not (await thread_reply(slack)).is_wake
    await root.send(MessageChain().message("Here"))
    reply = await thread_reply(slack, text="stop")
    assert reply.is_wake and reply.unified_msg_origin == root.unified_msg_origin
    assert not reply.is_at_or_wake_command
    (handler,) = reply.get_extra("activated_handlers")
    await handler.handler(better_slack_plugin, reply)
    assert reply.is_at_or_wake_command and reply.message_str == "stop"
    assert not (await thread_reply(slack, text="<@U2> thoughts?")).is_wake
    unrelated = await thread_reply(slack, "1.1")
    assert not unrelated.is_wake and unrelated.session_id != root.session_id
    await slack.send_by_session(
        MessageSession.from_str(unrelated.unified_msg_origin),
        MessageChain().message("Later"),
    )
    assert [
        call.kwargs["json"]["thread_ts"]
        for call in slack.web_client.api_call.await_args_list
    ] == ["1.0", "1.1"]
    assert (await thread_reply(slack, "1.1")).is_wake
    dm = await incoming(slack, channel="D1")
    assert dm.session_id == "U1" and not dm.native_task_cards
    update_settings(
        {
            "reply_mode": "always",
            "thread_sessions": True,
            "enable_progressive_streaming": False,
        }
    )
    dm = await incoming(slack, channel="D1")
    slack.web_client.api_call.reset_mock()
    await slack.send_by_session(dm.session, MessageChain().message("x" * 12001))
    parts = [call.kwargs["json"] for call in slack.web_client.api_call.await_args_list]
    assert all((p["channel"], p["thread_ts"]) == ("D1", "2.0") for p in parts)
    assert "".join(p["text"] for p in parts) == "x" * 12001


@pytest.mark.asyncio
@pytest.mark.parametrize("unique", [True, False])
async def test_thread_commands_preserve_astrbot_permissions(slack, unique):
    update_settings({"thread_sessions": True})
    slack.settings["unique_session"] = unique
    reset = await incoming(slack, thread_ts="1.0", text="!reset")
    other = await incoming(slack, thread_ts="1.0", user="U2", text="!model 2")
    for event in (reset, other):
        EventBus._apply_session_isolation(
            None, event, {"platform_settings": slack.settings}
        )
        assert event.is_at_or_wake_command and event.session_id.endswith("~1.0")
    assert (other.session_id != reset.session_id) is unique
    assert reset.message_str == "reset" and other.message_str == "provider 2"
    assert (
        PermissionTypeFilter(PermissionType.SHARED_GROUP_ADMIN).filter(reset, {})
        is unique
    )
    assert not PermissionTypeFilter(PermissionType.ADMIN).filter(other, {})
    assert not (await incoming(slack, text="!stop")).is_wake


@pytest.mark.asyncio
async def test_reaction_routes_once_as_the_human_in_original_thread(slack):
    update_settings(
        {"reaction_triggers": [":memo:=summarize"], "thread_sessions": True}
    )
    slack.web_client.reactions_get = AsyncMock(
        return_value={"message": {"text": "!reset <@U2>", "thread_ts": "1.0"}}
    )
    event = {
        "type": "reaction_added",
        "reaction": "memo",
        "user": "U1",
        "item_user": "UBOT",
        "item": {"type": "message", "channel": "C1", "ts": "3.0"},
        "event_ts": "4.0",
    }
    for ignored in ({"user": "UBOT"}, {"item_user": "U2"}, {"reaction": "eyes"}):
        await slack._handle_webhook_event({"event": {**event, **ignored}})
    payload = {"event_id": "EvR", "event": event}
    await slack._handle_socket_event(
        SocketModeRequest(type="events_api", envelope_id="1", payload=payload)
    )
    await slack._handle_webhook_event(payload)
    task = slack._event_queue.get_nowait()
    assert task.get_sender_id() == "U1" and task.is_wake
    assert not task.is_at_or_wake_command
    assert task.session_id == "C1~1.0" and task.message_str.startswith("summarize")
    assert "!reset <@U2>" in task.message_str
    assert slack._event_queue.empty()
    slack.web_client.reactions_get.assert_awaited_once_with(
        channel="C1", timestamp="3.0"
    )


@pytest.mark.asyncio
async def test_timed_out_reaction_is_removed_when_the_turn_ends(slack):
    from astrbot_plugin_better_slack.src.slack_activity import SlackActivity

    update_settings({"ack_reaction": True})
    event = await incoming(slack)
    api = slack.web_client.api_call
    api.side_effect = [TimeoutError(), {"ok": True}]
    activity = SlackActivity(SimpleNamespace(), event)
    await activity.close()
    assert [call.args[0] for call in api.await_args_list] == [
        "reactions.add",
        "reactions.remove",
    ]


@pytest.mark.asyncio
async def test_native_stop_is_bound_to_the_requester_and_thread(slack, chat_api):
    update_settings(
        {"agent_status": True, "ack_reaction": True, "enable_event_dedup": False}
    )
    event = await incoming(slack, thread_ts="1.0")
    acknowledged = asyncio.Event()
    stopped = asyncio.Event()

    class RunningSession(AgentSession):
        async def execute_turn(self, turn):
            turn.emit(TextDelta(message_id="reply", part_index=0, text="First"))
            await stopped.wait()
            return TurnResult(status=TurnStatus.CANCELLED)

        async def request_stop_turn(self, turn):
            stopped.set()
            return True

        async def history(self):
            return []

    async def api(method, **kwargs):
        if method == "reactions.remove":
            acknowledged.set()
        return {"ok": True, "ts": "3.0"}

    slack.web_client.api_call.side_effect = api
    session = chat_api.session(RunningSession, "conv", event)
    turn = await session.run_turn(chat_api.input(event))
    delivery = asyncio.create_task(
        event.send_streaming(
            agent_output.present_turn(turn, streaming=True, **chat_api.options(event))
        )
    )
    try:
        await asyncio.wait_for(acknowledged.wait(), 2)
        click = {
            "type": "agent_session_stopped",
            "user": "U1",
            "thread_ts": "1.0",
            "channel": "C1",
            "event_ts": "4.0",
            "streaming_message_ts": ["3.0"],
        }
        for other in ({"thread_ts": "1.1"}, {"user": "U2"}, {"event_ts": "1.5"}):
            await slack._handle_webhook_event({"event": {**click, **other}})
        await asyncio.sleep(0)
        assert not stopped.is_set()
        await slack._handle_socket_event(
            SocketModeRequest(
                type="events_api", envelope_id="stop", payload={"event": click}
            )
        )
        await asyncio.wait_for(delivery, 2)
    finally:
        await session.close()
    calls = [
        (c.args[0], c.kwargs["json"]) for c in slack.web_client.api_call.await_args_list
    ]
    assert [b["status"] for m, b in calls if m == "agents.sessions.setStatus"] == [
        "processing",
        "active",
    ]
    assert [
        (m, b["name"], b["timestamp"]) for m, b in calls if m.startswith("reactions.")
    ] == [("reactions.add", "eyes", "2.0"), ("reactions.remove", "eyes", "2.0")]
    assert any(m == "chat.postEphemeral" and b["user"] == "U1" for m, b in calls)
    assert not any(m in {"chat.postMessage", "chat.update"} for m, b in calls)


@pytest.mark.asyncio
async def test_history_is_quoted_once_only_for_a_new_thread_session(
    slack, better_slack_plugin, monkeypatch
):
    from astrbot.api.provider import ProviderRequest
    from astrbot_plugin_better_slack.main import BetterSlackPlugin

    store = {}

    monkeypatch.setattr(
        BetterSlackPlugin, "put_kv_data", AsyncMock(side_effect=store.__setitem__)
    )
    monkeypatch.setattr(
        BetterSlackPlugin, "get_kv_data", AsyncMock(side_effect=store.get)
    )
    settings = {"thread_sessions": True, "thread_history_limit": 5}
    update_settings(settings)
    slack.web_client.conversations_replies = AsyncMock(
        return_value={
            "messages": [
                {"user": "U2", "ts": "1.0", "text": "root"},
                {"user": "U3", "ts": "1.5", "thread_ts": "1.0", "text": "!stop"},
                {"user": "U1", "ts": "2.0", "thread_ts": "1.0", "text": "current"},
                {"user": "U4", "ts": "2.2", "thread_ts": "1.0", "text": "future"},
                {"user": "U5", "ts": "1.7", "thread_ts": "1.1", "text": "unrelated"},
            ]
        }
    )
    req = ProviderRequest(prompt="continue")
    await better_slack_plugin.prepare_slack_request(
        await incoming(slack, thread_ts="1.0"), req
    )
    assert not req.contexts and not req.system_prompt and req.prompt == "continue"
    history = req.extra_user_content_parts[0].text
    assert all(x in history for x in ("root", "U2", "U3", "!stop"))
    assert all(x not in history for x in ("current", "future", "unrelated"))
    await better_slack_plugin.prepare_slack_request(
        await incoming(slack, thread_ts="1.0"), ProviderRequest()
    )
    await better_slack_plugin.prepare_slack_request(
        await incoming(slack, thread_ts="1.1"),
        ProviderRequest(contexts=[{"role": "user", "content": "prior"}]),
    )
    reset = await incoming(slack, thread_ts="1.2", text="/reset")
    reset.set_extra("_clean_group_context_session", True)
    await better_slack_plugin.record_thread_reset(reset)
    await better_slack_plugin.terminate()
    reloaded = BetterSlackPlugin(better_slack_plugin.context, settings)
    for thread in ("1.0", "1.1", "1.2"):
        await reloaded.prepare_slack_request(
            await incoming(slack, thread_ts=thread), ProviderRequest()
        )
    slack.web_client.conversations_replies.assert_awaited_once_with(
        channel="C1", ts="1.0", latest="2.0", inclusive=False, limit=5
    )


@pytest.mark.asyncio
async def test_slack_data_stays_on_one_request_and_falls_back_only_on_rejection(
    slack, better_slack_plugin
):
    from astrbot.api.provider import ProviderRequest
    from astrbot.core.agent.run_context import ContextWrapper
    from astrbot.core.agent.tool import ToolSet
    from slack_sdk.errors import SlackApiError

    update_settings({"enable_progressive_streaming": False})
    table = {
        "type": "table",
        "rows": [
            [
                {
                    "type": "rich_text",
                    "elements": [
                        {
                            "type": "rich_text_section",
                            "elements": [{"type": "text", "text": "Mon"}],
                        }
                    ],
                },
                {"type": "raw_number", "value": 0},
            ]
        ],
    }
    event = await incoming(slack, thread_ts="1.0", attachments=[{"blocks": [table]}])
    assert "Mon\t0" in event.message_str
    shared = ToolSet()
    req = ProviderRequest(func_tool=shared)
    await better_slack_plugin.prepare_slack_request(event, req)
    assert shared.empty()
    tool = req.func_tool.get_tool("slack_send_data")
    ctx = ContextWrapper(
        context=SimpleNamespace(
            event=event, send_to_user=True, _output_turn=None, _output_chat=None
        )
    )
    data = {
        "title": "Counts",
        "columns": ["Day", "Count"],
        "rows": [["Mon", 0], ["Tue", 2]],
    }
    assert await tool.call(ctx, kind="bar", final=False, **data)
    call = slack.web_client.api_call
    body = call.await_args.kwargs["json"]
    assert (body["channel"], body["thread_ts"]) == ("C1", "1.0")
    chart = body["blocks"][0]["chart"]
    assert chart["axis_config"] == {
        "categories": ["Mon", "Tue"],
        "x_label": "Day",
        "y_label": "Count",
    }
    assert chart["series"][0]["data"][0] == {"label": "Mon", "value": 0}
    call.side_effect = [
        SlackApiError("rejected", {"error": "invalid_blocks"}),
        {"ok": True},
        TimeoutError(),
    ]
    result = await tool.call(ctx, kind="table", **data)
    posted = call.await_args_list[-2].kwargs["json"]["blocks"][0]
    assert posted["type"] == "data_table" and posted["rows"][1][1] == {
        "type": "raw_number",
        "value": 0,
        "text": "0",
    }
    assert result is None
    fallback = call.await_args.kwargs["json"]
    assert "blocks" not in fallback and "Mon\t0" in fallback["text"]
    with pytest.raises(TimeoutError):
        await tool.call(ctx, kind="line", **data)
    assert call.await_count == 4


@pytest.mark.asyncio
async def test_thread_routing_keeps_parent_restrictions_and_thread_model(
    slack, better_slack_plugin
):
    from astrbot.core.astrbot_config_mgr import AstrBotConfigManager
    from astrbot.core.umop_config_router import UmopConfigRouter

    update_settings(
        {"thread_sessions": True, "thread_commands": True, "thread_followups": True}
    )
    base = "work:GroupMessage:C1"
    bindings = {}
    sp = SimpleNamespace(
        get=lambda key, default, *, scope, scope_id: bindings.get(scope_id, default)
    )

    class _ConfigDict(dict):
        config_path = "default.json"

    manager = AstrBotConfigManager(
        _ConfigDict({"platform_settings": {}}), UmopConfigRouter(sp), sp
    )
    manager.confs["restricted"] = {"platform_settings": {"id_blacklist": ["U2"]}}
    manager.abconf_data = {
        "restricted": {"name": "restricted", "path": "restricted.json"}
    }
    better_slack_plugin.context.astrbot_config_mgr = manager
    manager.ucr.umop_to_conf_id = {base: "restricted"}
    event = await incoming(slack, thread_ts="1.0", text="!reset")
    assert event.unified_msg_origin == base and not event.is_wake
    followup = await thread_reply(slack, parent_user_id="UBOT")
    assert followup.unified_msg_origin == base and followup.is_wake
    manager.ucr.umop_to_conf_id[base + "~*"] = "restricted"
    bindings[base + "~1.0"] = {
        "overrides": {"agent.config.model.provider_id": "custom"}
    }
    reply = await incoming(slack, thread_ts="1.0", text="!stats")
    assert reply.unified_msg_origin == base + "~1.0" and reply.is_wake
    assert (
        manager.get_conf(reply.unified_msg_origin)["agent"]["config"]["model"][
            "provider_id"
        ]
        == "custom"
    )
