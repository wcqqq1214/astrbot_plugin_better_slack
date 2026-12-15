"""Structured error reporting hooks for tool failures and direct tool sends."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from contextlib import aclosing
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps

from astrbot.core.agent.runners.tool_loop_agent_runner import ToolLoopAgentRunner
from astrbot.core.astr_agent_runtime.tool_executor import FunctionToolExecutor
from astrbot.core.astr_agent_runtime.tools import computer_tools
from astrbot.core.astr_agent_runtime.tools.computer_tools import (
    python as computer_python,
)
from astrbot.core.astr_agent_runtime.tools.message_tools import SendMessageToUserTool
from astrbot.core.platform.sources.slack.slack_event import SlackMessageEvent
from mcp.types import CallToolResult, TextContent

from .config_state import SETTINGS

_STATE_ATTR = "_better_slack_executor_state"
_FILE_AND_PYTHON_TOOLS = (
    computer_tools.PythonTool,
    computer_tools.LocalPythonTool,
    computer_tools.FileWriteTool,
    computer_tools.FileEditTool,
    computer_tools.GrepTool,
    computer_tools.FileUploadTool,
    computer_tools.FileDownloadTool,
)
_SHELL_EXIT_RE = re.compile(r"^Command completed with exit code (\d+)\b")
_NO_RETURN_PLACEHOLDER = (
    "The tool has no return value, or has sent the result directly to the user."
)
_DIRECT_FAIL_PREFIX = "Direct tool delivery failed or is unconfirmed:"


@dataclass
class _ToolCall:
    delivery_error: Exception | None = None
    python_result: CallToolResult | None = None


_CURRENT_CALL: ContextVar[_ToolCall | None] = ContextVar(
    "_better_slack_call", default=None
)


def record_direct_send_error(exc: Exception) -> None:
    """Capture a failed Slack send before the executor converts it to None."""
    call = _CURRENT_CALL.get()
    if call is not None:
        call.delivery_error = exc


def _is_shell_failure_text(text: str, action: str | None = None) -> bool:
    if text.startswith(("Error ", "Error:", "Permission denied", "error:")):
        return True
    if match := _SHELL_EXIT_RE.match(text):
        return int(match.group(1)) != 0
    if action in {"terminate", "interrupt"}:
        return False
    stripped = text.lstrip()
    if not stripped.startswith("{"):
        return False
    try:
        payload = json.loads(stripped)
    except (json.JSONDecodeError, TypeError):
        return False
    if not isinstance(payload, dict):
        return False
    return payload.get("exit_code") not in (None, 0) or payload.get("status") in {
        "failed",
        "timed_out",
        "output_limited",
    }


def _is_fs_or_python_error(text: str) -> bool:
    return text.startswith(
        (
            "Error ",
            "Error:",
            "error:",
            "Permission denied",
        )
    ) or (
        "access is restricted for this user" in text
        or "is blocked for this user" in text
        or "execution was blocked" in text
    )


_NON_EXEC_MESSAGE_ERRORS = (
    "error: messages parameter is empty",
    "error: invalid session:",
    "error: Permission denied.",
)
_NON_EXEC_MESSAGE_SUBSTRINGS = (
    "should be an object.",
    ".type is required.",
    ".text is required",
    "for record component.",
    "for video component.",
    "for file component.",
    ".mention_user_id is required",
    "unsupported message type ",
)


def _is_message_tool_error(text: str) -> bool:
    if not text.startswith("error: "):
        return False
    if text.startswith(_NON_EXEC_MESSAGE_ERRORS):
        return False
    return not any(part in text for part in _NON_EXEC_MESSAGE_SUBSTRINGS)


def _failed(tool, item: CallToolResult, action: str | None) -> bool:
    if len(item.content) != 1 or not isinstance(item.content[0], TextContent):
        return False
    text = item.content[0].text
    if isinstance(
        tool, (computer_tools.ExecuteShellTool, computer_tools.ShellSessionTool)
    ):
        return _is_shell_failure_text(text, action)
    if isinstance(tool, SendMessageToUserTool):
        return _is_message_tool_error(text)
    if isinstance(tool, computer_tools.FileReadTool):
        # Successful reads return the file body verbatim, including error logs.
        return text.startswith(
            (
                "Error reading file: ",
                "Error: Read access is restricted for this user.",
                "Error: Access denied:",
                "Error: [Errno ",
                "error: Permission denied. Local computer tools",
            )
        ) or (text.startswith("Error: '") and "' is a directory, not a file." in text)
    if isinstance(tool, _FILE_AND_PYTHON_TOOLS):
        return _is_fs_or_python_error(text)
    return False


async def _execute_local(results, tool, action):
    call = _ToolCall()
    token = _CURRENT_CALL.set(call)
    saw_error = False
    try:
        async with aclosing(results):
            async for item in results:
                if isinstance(item, CallToolResult):
                    if (
                        not item.isError
                        and item is not call.python_result
                        and _failed(tool, item, action)
                    ):
                        item = item.model_copy(update={"isError": True})
                    saw_error |= item.isError
                elif item is None and call.delivery_error is not None and not saw_error:
                    yield CallToolResult(
                        isError=True,
                        content=[
                            TextContent(
                                type="text",
                                text=f"{_DIRECT_FAIL_PREFIX} {call.delivery_error}",
                            )
                        ],
                    )
                    call.delivery_error = None
                # None is also the runner's signal to end a direct-delivery turn.
                yield item
    finally:
        _CURRENT_CALL.reset(token)


async def _handle_function_tools(results):
    async with aclosing(results):
        async for result in results:
            if (
                result.kind == "tool_call_result_blocks"
                and result.tool_call_result_blocks
            ):
                blocks = result.tool_call_result_blocks
                failed_ids = {
                    b.tool_call_id
                    for b in blocks
                    if isinstance(b.content, str)
                    and b.content.startswith(_DIRECT_FAIL_PREFIX)
                }
                if failed_ids:
                    blocks[:] = [
                        b
                        for b in blocks
                        if not (
                            b.tool_call_id in failed_ids
                            and isinstance(b.content, str)
                            and b.content.startswith(_NO_RETURN_PLACEHOLDER)
                        )
                    ]
            yield result


async def _handle_python_result(original, result, agent_context):
    response = await original(result, agent_context)
    # Successful stdout may itself start with "error:". Use the runtime's error field.
    if result.get("data", {}).get("error"):
        response.isError = True
    call = _CURRENT_CALL.get()
    if call is not None:
        call.python_result = response
    return response


def install() -> Callable[[], None]:
    """Limit tool result processing to executions owned by a Slack event."""
    state = getattr(FunctionToolExecutor, _STATE_ATTR, None)
    if state is None:
        state = {}

        def enabled(event):
            return (
                state
                and state["settings"].enable_structured_tool_errors
                and isinstance(event, SlackMessageEvent)
            )

        execute = FunctionToolExecutor._execute_local.__func__
        handle = ToolLoopAgentRunner._handle_function_tools
        python_result = computer_python.handle_result

        @wraps(execute)
        def execute_local(cls, tool, run_context, **tool_args):
            results = execute(cls, tool, run_context, **tool_args)
            if enabled(run_context.context.event):
                return state["execute_local"](results, tool, tool_args.get("action"))
            return results

        @wraps(handle)
        def handle_function_tools(self, req, llm_response):
            results = handle(self, req, llm_response)
            if enabled(getattr(self.run_context.context, "event", None)):
                return state["handle_function_tools"](results)
            return results

        @wraps(python_result)
        async def handle_result(result, agent_context):
            if enabled(agent_context.event):
                return await state["handle_result"](
                    python_result, result, agent_context
                )
            return await python_result(result, agent_context)

        FunctionToolExecutor._execute_local = classmethod(execute_local)
        ToolLoopAgentRunner._handle_function_tools = handle_function_tools
        computer_python.handle_result = handle_result
        setattr(FunctionToolExecutor, _STATE_ATTR, state)

    generation = object()
    state.update(
        generation=generation,
        settings=SETTINGS,
        execute_local=_execute_local,
        handle_function_tools=_handle_function_tools,
        handle_result=_handle_python_result,
    )

    def remove() -> None:
        if state.get("generation") is generation:
            state.clear()

    return remove
