"""Load and activate the Slack Enhanced plugin against unmodified AstrBot for tests."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_NAME = "astrbot_plugin_slack_enhanced"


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


@pytest.fixture(autouse=True)
def slack_enhanced_plugin():
    """Activate plugin runtime hooks for each test and restore on teardown."""
    from astrbot_plugin_slack_enhanced.main import SlackEnhancedPlugin

    context = SimpleNamespace(platform_manager=SimpleNamespace(platform_insts=[]))
    plugin = SlackEnhancedPlugin(
        context,
        config={
            "enable_progressive_streaming": True,
            "native_task_cards": False,
            "enable_event_dedup": True,
            "enable_structured_tool_errors": True,
        },
    )
    yield plugin
    from astrbot_plugin_slack_enhanced.src import runtime

    runtime.terminate()
