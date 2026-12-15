"""Optional task progress, independent of Slack answer delivery."""

import asyncio
import re
import time
from copy import copy
from dataclasses import dataclass
from typing import TYPE_CHECKING

from astrbot.api import logger
from astrbot.api.event import MessageChain
from astrbot.api.message_components import Json
from slack_sdk.errors import SlackApiError

from .slack_activity import stream_close_options
from .slack_threads import reply_target

if TYPE_CHECKING:
    from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent

_PROGRESS_REQUEST_TIMEOUT = 3.0
_TOOL_TITLES = {
    "astrbot_file_read_tool": "读取文件",
    "astrbot_file_write_tool": "写入文件",
    "astrbot_file_edit_tool": "编辑文件",
    "astrbot_grep_tool": "搜索文件",
    "astrbot_execute_shell": "执行命令",
    "astrbot_execute_python": "运行 Python",
    "astrbot_execute_ipython": "运行 Python",
    "astrbot_execute_browser": "浏览网页",
    "astr_kb_search": "检索知识库",
    "send_message_to_user": "发送消息",
    "slack_send_data": "发送表格或图表",
    "get_group_message_history": "查询聊天记录",
}


@dataclass(slots=True)
class _TaskRow:
    id: str
    name: str
    started: float | None
    count: int = 1
    elapsed: float = 0


class SlackTaskCards:
    """Maintain one native plan stream for the current reply.

    Args:
        event: Slack event with an existing thread destination.
    """

    def __init__(self, event: "SlackMessageEvent") -> None:
        self.event = event
        self.target = reply_target(event)
        self.ts: str | None = None
        self.plan_title = "AstrBot 工具进度"
        self.started: float | None = None
        self.running: dict[str, _TaskRow] = {}
        self.last_success: _TaskRow | None = None
        self.finished = 0
        self.failed = 0
        self.tasks: dict[str, dict] = {}
        self.pending: dict[str, dict] = {}
        self.retry_at = 0.0
        self.disabled = False
        self.fallback = not callable(
            getattr(event.web_client, "chat_startStream", None)
        )
        self.fallback_ts: str | None = None

    def _fallback_text(self, *, closing: bool = False) -> str:
        """Render recent tasks and summarize older states without discarding them.

        Args:
            closing: Label unfinished tasks as unconfirmed during cleanup.

        Returns:
            Progress text with at most eight task rows and one summary row.
        """
        statuses = {
            "in_progress": "状态未确认" if closing else "进行中",
            "complete": "已完成",
            "error": "失败",
        }
        tasks = list({**self.tasks, **self.pending}.values())
        lines = [self.plan_title]
        if len(tasks) > 8:
            older = tasks[:-8]
            counts = dict.fromkeys(statuses, 0)
            for task in older:
                counts[task["status"]] += 1
            lines.append(
                f"较早 {len(older)} 项："
                + " · ".join(
                    f"{statuses[status]} {count}"
                    for status, count in counts.items()
                    if count
                )
            )
        for task in tasks[-8:]:
            lines.append(f"• {task['title']}：{statuses[task['status']]}")
        return "\n".join(lines)

    async def _request(self, method: str, **kwargs):
        """Send optional progress without sleeping or retrying SDK writes.

        Args:
            method: Slack SDK method name.
            **kwargs: Request payload.

        Returns:
            Slack's response.

        Raises:
            SlackApiError: Slack rejected the request; rate limits set a cooldown.
            asyncio.TimeoutError: The progress request exceeded its time budget.
        """
        client = copy(self.event.web_client)
        client.retry_handlers = []
        try:
            # Optional progress must not hold up tool execution or turn cleanup.
            return await asyncio.wait_for(
                getattr(client, method)(**kwargs), timeout=_PROGRESS_REQUEST_TIMEOUT
            )
        except Exception as exc:
            error = type(exc).__name__
            if isinstance(exc, SlackApiError):
                code = exc.response.get("error")
                if isinstance(code, str) and re.fullmatch(r"[a-z_]{1,64}", code):
                    error = code
            # SDK exception strings and tracebacks may contain request/response data.
            logger.warning(
                "Slack task progress request failed: method=%s error=%s.",
                method,
                error,
            )
            if isinstance(exc, SlackApiError) and exc.response.get("error") in {
                "ratelimited",
                "rate_limited",
            }:
                headers = getattr(exc.response, "headers", {}) or {}
                try:
                    delay = float(
                        headers.get("Retry-After", headers.get("retry-after", "1"))
                    )
                except (TypeError, ValueError):
                    delay = 1.0
                self.retry_at = time.monotonic() + max(1.0, delay)
            raise

    def _task_update(self, data: dict, starting: bool) -> dict | None:
        execution = str(data["id"])
        at = data.get("at")
        if starting:
            name = " ".join(str(data.get("name") or "Tool").split()) or "Tool"
            if self.last_success and self.last_success.name == name:
                row = self.last_success
                row.started = at
                row.count += 1
            else:
                row = _TaskRow(execution, name, at)
            self.last_success = None
            self.running[execution] = row
            status = "in_progress"
        else:
            if execution not in self.running:
                return None
            row = self.running.pop(execution)
            status = "error" if data.get("is_error") else "complete"
            self.finished += 1
            if status == "error":
                self.failed += 1
            elif not self.running:
                self.last_success = row
            if at is not None and row.started is not None:
                row.elapsed += at - row.started

        title = _TOOL_TITLES.get(row.name, row.name)
        if row.name.startswith("web_search_"):
            title = "搜索网页"
        suffix = f" ×{row.count}" if row.count > 1 else ""
        if at is not None:
            if self.started is None:
                self.started = at
            total = self.finished + len(self.running)
            self.plan_title = (
                f"AstrBot 工具进度 · {self.finished}/{total} · {at - self.started:.1f}s"
            )
            if self.failed:
                self.plan_title += f" · {self.failed} 项失败"
            if not starting:
                suffix += f" · {row.elapsed:.1f}s"
        if len(title) + len(suffix) > 120:
            title = title[: 117 - len(suffix)].rstrip() + "..."
        return {
            "type": "task_update",
            "id": row.id,
            "title": title + suffix,
            "status": status,
        }

    async def update(self, chain: MessageChain) -> None:
        """Apply a structured tool start or result without exposing tool arguments.

        Args:
            chain: Tool metadata emitted by the agent runner.
        """
        if self.disabled or not chain.chain or not isinstance(chain.chain[0], Json):
            return
        data = chain.chain[0].data
        if not isinstance(data, dict) or not data.get("id"):
            return
        task = self._task_update(data, chain.type == "tool_call")
        if task is None:
            return
        task_id = task["id"]
        # Keep an unconfirmed result pending until Slack acknowledges the update.
        self.tasks[task_id] = {**task, "status": "in_progress"}
        self.pending[task_id] = task
        if time.monotonic() < self.retry_at:
            return
        plan = {"type": "plan_update", "title": self.plan_title}
        if not self.fallback:
            try:
                if self.ts is not None:
                    try:
                        await self._request(
                            "chat_appendStream",
                            channel=self.target.channel,
                            ts=self.ts,
                            chunks=[
                                *self.pending.values(),
                                *([plan] if self.started is not None else []),
                            ],
                        )
                    except SlackApiError as exc:
                        if (
                            exc.response.get("error")
                            != "message_not_in_streaming_state"
                        ):
                            raise
                        # Slack confirmed the old card is sealed. Reopen once with
                        # the full state; uncertain writes must never reach here.
                        self.ts = None
                if self.ts is None:
                    team = self.target.team
                    if not team:
                        team = (await self._request("auth_test"))["team_id"]
                    response = await self._request(
                        "chat_startStream",
                        channel=self.target.channel,
                        thread_ts=self.target.thread,
                        recipient_user_id=self.event.get_sender_id(),
                        recipient_team_id=team,
                        task_display_mode="plan",
                        chunks=[
                            plan,
                            *{**self.tasks, **self.pending}.values(),
                        ],
                    )
                    self.ts = response["ts"]
                self.tasks.update(self.pending)
                self.pending.clear()
                return
            except Exception as exc:  # noqa: BLE001
                if isinstance(exc, SlackApiError) and exc.response.get("error") in {
                    "ratelimited",
                    "rate_limited",
                }:
                    return
                # Only explicit capability/format rejections allow a text fallback.
                # Unknown write outcomes must never create another progress stream.
                self.fallback = isinstance(exc, SlackApiError) and exc.response.get(
                    "error"
                ) in {
                    "missing_scope",
                    "feature_not_enabled",
                    "invalid_method",
                    "unknown_method",
                    "not_allowed",
                    "streaming_not_allowed",
                    "invalid_arguments",
                    "invalid_blocks",
                    "message_not_in_streaming_state",
                }
                self.disabled = not self.fallback
                logger.warning(
                    "Slack task cards unavailable; %s. Answer delivery continues.",
                    "switching to text progress"
                    if self.fallback
                    else "progress updates disabled",
                )
                await self.close()
        if self.fallback:
            try:
                response = await self._request(
                    "chat_update" if self.fallback_ts else "chat_postMessage",
                    channel=self.target.channel,
                    **(
                        {"ts": self.fallback_ts}
                        if self.fallback_ts
                        else {"thread_ts": self.target.thread}
                    ),
                    text=self._fallback_text(),
                    parse="full",
                )
                self.fallback_ts = response["ts"]
                self.tasks.update(self.pending)
                self.pending.clear()
            except Exception as exc:  # noqa: BLE001
                if isinstance(exc, SlackApiError) and exc.response.get("error") in {
                    "ratelimited",
                    "rate_limited",
                }:
                    return
                self.disabled = True
                logger.warning(
                    "Slack text progress updates disabled; answer delivery continues."
                )

    async def close(self) -> None:
        """Seal progress without allowing cleanup failures to suppress the answer."""
        if (
            self.fallback_ts
            and not self.disabled
            and time.monotonic() >= self.retry_at
            and (
                self.pending
                or any(task["status"] == "in_progress" for task in self.tasks.values())
            )
        ):
            # Attempt cleanup once; never resume progress after an uncertain write.
            self.disabled = True
            try:
                await self._request(
                    "chat_update",
                    channel=self.target.channel,
                    ts=self.fallback_ts,
                    text=self._fallback_text(closing=True),
                    parse="full",
                )
            except Exception:  # noqa: BLE001
                logger.warning(
                    "Slack text progress cleanup failed; no retry scheduled."
                )
        if not self.ts or self.ts in self.event.get_extra(
            "better_slack_closed_streams", ()
        ):
            return
        channel = self.target.channel
        try:
            tasks = dict(self.tasks)
            if not self.disabled and not self.fallback:
                tasks.update(self.pending)
            unconfirmed_suffix = "（状态未确认）"
            pending = [
                {
                    **task,
                    "status": "error",
                    "title": task["title"][: 120 - len(unconfirmed_suffix)].rstrip()
                    + unconfirmed_suffix,
                }
                if task["status"] == "in_progress"
                else task
                for key, task in tasks.items()
                if task["status"] == "in_progress"
                or (key in self.pending and not self.disabled and not self.fallback)
            ]
            if pending and self.started is not None:
                pending.append({"type": "plan_update", "title": self.plan_title})
            # stopStream has its own rate limit and can seal the final snapshot
            # even while appendStream is cooling down. Never replay these chunks.
            await self._request(
                "chat_stopStream",
                channel=channel,
                ts=self.ts,
                **({"chunks": pending} if pending else {}),
                **stream_close_options(
                    self.event.web_client, channel, self.target.thread
                ),
            )
        except Exception:  # noqa: BLE001
            logger.warning("Slack task-card cleanup failed; no retry scheduled.")
        finally:
            self.ts = None
