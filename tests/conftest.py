"""Load and activate the Better Slack plugin against unmodified AstrBot for tests."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_NAME = "astrbot_plugin_better_slack"


def _load_plugin_package():
    if PACKAGE_NAME in sys.modules:
        return sys.modules[PACKAGE_NAME]
    spec = importlib.util.spec_from_file_location(
        PACKAGE_NAME,
        PLUGIN_ROOT / "__init__.py",
        submodule_search_locations=[str(PLUGIN_ROOT)],
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[PACKAGE_NAME] = module
    spec.loader.exec_module(module)
    return module


_plugin_pkg = _load_plugin_package()


@pytest.fixture
def chat_api():
    """Use the host's real chat contract on both sides of the 4.30.5 refactor."""
    from astrbot.core.agent.runtime import AgentInput, AgentPermissions

    separate_event = "event" not in AgentInput.__dataclass_fields__

    def make_input(event):
        if separate_event:
            return AgentInput(permissions=AgentPermissions())
        return AgentInput(event=event, permissions=AgentPermissions())

    def session(cls, name, event):
        if separate_event:
            return cls(name)
        return cls(name, event.unified_msg_origin)

    def options(event):
        return {"event": event} if separate_event else {}

    return SimpleNamespace(
        separate_event=separate_event,
        input=make_input,
        session=session,
        options=options,
    )


@pytest.fixture(autouse=True)
def better_slack_plugin():
    """Activate plugin runtime hooks for each test and restore on teardown."""
    from astrbot_plugin_better_slack.main import BetterSlackPlugin

    context = SimpleNamespace(platform_manager=SimpleNamespace(platform_insts=[]))
    plugin = BetterSlackPlugin(context, config={})
    yield plugin
    from astrbot_plugin_better_slack.src import runtime

    runtime.terminate()
