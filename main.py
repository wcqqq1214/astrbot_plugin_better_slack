"""AstrBot entry point for the Better Slack plugin."""

from __future__ import annotations

from astrbot.api import AstrBotConfig
from astrbot.api.star import Context, Star, register

from .src import runtime

__all__ = ["BetterSlackPlugin"]


@register(
    "astrbot_plugin_better_slack",
    "wcqqq1214",
    "为 Slack 提供原生 Markdown、渐进式流式回复、任务进度卡片与事件去重。",
    "1.0.0",
)
class BetterSlackPlugin(Star):
    """Runtime-patching plugin enhancing AstrBot's Slack adapter."""

    def __init__(
        self,
        context: Context,
        config: AstrBotConfig | None = None,
    ) -> None:
        super().__init__(context)
        self.config = config if config is not None else AstrBotConfig()
        runtime.configure(context, self.config)

    async def initialize(self) -> None:
        """Bind active Slack adapters and finalize hook setup."""
        await runtime.initialize(self.context)

    async def terminate(self) -> None:
        """Restore original AstrBot Slack and pipeline behavior on unload."""
        runtime.terminate()
