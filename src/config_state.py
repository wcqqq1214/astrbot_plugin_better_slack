"""Shared runtime configuration state for plugin hooks."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class PluginSettings:
    """Mutable live configuration shared across active runtime patches."""

    enable_progressive_streaming: bool = True
    native_task_cards: bool = False
    enable_event_dedup: bool = True
    enable_structured_tool_errors: bool = True


SETTINGS = PluginSettings()


def update_settings(config: object) -> None:
    """Refresh runtime toggles from AstrBotConfig or a plain dict."""
    getter = getattr(config, "get", None)
    if not callable(getter):
        return
    SETTINGS.enable_progressive_streaming = bool(
        getter("enable_progressive_streaming", True)
    )
    SETTINGS.native_task_cards = bool(getter("native_task_cards", False))
    SETTINGS.enable_event_dedup = bool(getter("enable_event_dedup", True))
    SETTINGS.enable_structured_tool_errors = bool(
        getter("enable_structured_tool_errors", True)
    )
