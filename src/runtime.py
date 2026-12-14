"""Lifecycle coordinator for Slack enhanced runtime patches."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from astrbot.api import logger

from . import pipeline_patch, slack_patch, tool_error_patch
from .config_state import update_settings

_UNINSTALLERS: list[Callable[[], None]] = []
_CONTEXT: Any = None


def configure(context: Any, config: Any) -> None:
    """Apply configuration and install runtime hooks idempotently."""
    global _CONTEXT
    _CONTEXT = context
    update_settings(config)
    if not _UNINSTALLERS:
        _UNINSTALLERS.extend(
            [
                tool_error_patch.install(),
                slack_patch.install(),
                pipeline_patch.install(),
            ]
        )
    slack_patch.rebind_running_adapters(context, active=True)


async def initialize(context: Any) -> None:
    """Rebind any Slack adapters that initialized after plugin construction."""
    global _CONTEXT
    _CONTEXT = context
    slack_patch.rebind_running_adapters(context, active=True)
    logger.info(
        "Slack Enhanced runtime hooks ready: progressive streaming, task cards, event dedup, tool errors."
    )


def terminate() -> None:
    """Deactivate all runtime hooks and restore running Slack adapters."""
    while _UNINSTALLERS:
        remove = _UNINSTALLERS.pop()
        try:
            remove()
        except Exception:  # noqa: BLE001
            logger.warning("Failed to remove Slack Enhanced hook.", exc_info=True)
    if _CONTEXT is not None:
        try:
            slack_patch.rebind_running_adapters(_CONTEXT, active=False)
        except Exception:  # noqa: BLE001
            logger.warning("Failed to restore Slack adapters.", exc_info=True)
