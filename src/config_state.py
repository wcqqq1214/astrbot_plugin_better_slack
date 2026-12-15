"""Shared runtime configuration state for plugin hooks."""

from __future__ import annotations

from dataclasses import dataclass, field, fields


@dataclass(slots=True)
class PluginSettings:
    """Mutable live configuration shared across active runtime patches."""

    enable_progressive_streaming: bool = True
    native_task_cards: bool = False
    enable_event_dedup: bool = True
    enable_structured_tool_errors: bool = True
    reply_mode: str = "follow"
    thread_sessions: bool = False
    thread_followups: bool = False
    thread_commands: bool = False
    thread_history_limit: int = 0
    ack_reaction: bool = False
    agent_status: bool = False
    native_data_blocks: bool = False
    reaction_triggers: dict[str, str] = field(default_factory=dict)

    @property
    def present_turns(self) -> bool:
        """Whether Slack has work to do while AstrBot presents an agent turn."""
        return (
            self.enable_progressive_streaming or self.ack_reaction or self.agent_status
        )

    @property
    def route_threads(self) -> bool:
        """Whether thread routing is needed independently of Markdown."""
        return bool(
            self.reply_mode != "follow"
            or self.thread_sessions
            or self.thread_followups
            or self.agent_status
            or self.reaction_triggers
        )


SETTINGS = PluginSettings()


def update_settings(config: object) -> None:
    """Refresh runtime options from AstrBotConfig or a plain dict."""
    getter = getattr(config, "get", None)
    if not callable(getter):
        return
    for option in fields(SETTINGS):
        if option.name != "reaction_triggers":
            setattr(SETTINGS, option.name, getter(option.name, option.default))
    SETTINGS.thread_history_limit = min(20, max(0, SETTINGS.thread_history_limit))
    SETTINGS.reaction_triggers = {}
    for rule in getter("reaction_triggers", []):
        emoji, _, prompt = rule.partition("=")
        emoji = emoji.strip().strip(":")
        if emoji and prompt.strip():
            SETTINGS.reaction_triggers[emoji] = prompt.strip()
