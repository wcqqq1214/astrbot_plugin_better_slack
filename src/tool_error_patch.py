"""Structured error reporting hooks for tool failures and direct tool sends."""

from __future__ import annotations

import json
import re
from contextlib import aclosing
from contextvars import ContextVar
from functools import wraps
from typing import Any

from astrbot.core.agent.runners.tool_loop_agent_runner import ToolLoopAgentRunner
from astrbot.core.astr_agent_runtime.tool_executor import FunctionToolExecutor
from astrbot.core.astr_agent_runtime.tools.computer_tools import fs as computer_fs
from astrbot.core.astr_agent_runtime.tools.computer_tools import (
    python as computer_python,
)
from astrbot.core.astr_agent_runtime.tools.computer_tools import shell as computer_shell
from astrbot.core.astr_agent_runtime.tools.message_tools import SendMessageToUserTool
from mcp.types import CallToolResult, TextContent

from .config_state import SETTINGS

_STATE_ATTR = "_better_slack_tool_error_state"
_DIRECT_SEND_ERROR: ContextVar[list[Exception] | None] = ContextVar(
    "_better_slack_direct_send_error", default=None
)
_SHELL_EXIT_RE = re.compile(r"^Command completed with exit code (\d+)\b")
_NO_RETURN_PLACEHOLDER = (
    "The tool has no return value, or has sent the result directly to the user."
)
_DIRECT_FAIL_PREFIX = "Direct tool delivery failed or is unconfirmed:"


def _execution_error_result(message: str) -> CallToolResult:
    return CallToolResult(
        isError=True, content=[TextContent(type="text", text=message)]
    )


def record_direct_send_error(exc: Exception) -> None:
    """Record a failed direct tool delivery within the active executor turn."""
    state = getattr(FunctionToolExecutor, _STATE_ATTR, None)
    if not (state and state.get("active") and SETTINGS.enable_structured_tool_errors):
        return
    bucket = _DIRECT_SEND_ERROR.get()
    if bucket is not None:
        bucket.append(exc)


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


def install() -> callable:
    """Install structured tool error patches with generation-safe reload cleanup."""
    state = getattr(FunctionToolExecutor, _STATE_ATTR, None)
    first_install = state is None
    if first_install:
        state = {"active": False, "generation": None}

    async def execute_local(original, cls, tool, run_context, **tool_args):
        errors: list[Exception] = []
        saw_error_result = False
        token = _DIRECT_SEND_ERROR.set(errors)
        try:
            async for item in original(tool, run_context, **tool_args):
                if isinstance(item, CallToolResult) and item.isError:
                    saw_error_result = True
                if item is None and errors and not saw_error_result:
                    yield CallToolResult(
                        isError=True,
                        content=[
                            TextContent(
                                type="text",
                                text=f"{_DIRECT_FAIL_PREFIX} {errors[-1]!s}",
                            )
                        ],
                    )
                yield item
        finally:
            _DIRECT_SEND_ERROR.reset(token)

    async def handle_function_tools(original, self, req, llm_response):
        async for result in original(self, req, llm_response):
            blocks = getattr(result, "tool_call_result_blocks", None)
            if (
                getattr(result, "kind", None) == "tool_call_result_blocks"
                and isinstance(blocks, list)
                and len(blocks) > 1
            ):
                failed_ids = {
                    b.tool_call_id
                    for b in blocks
                    if isinstance(getattr(b, "content", None), str)
                    and b.content.startswith(_DIRECT_FAIL_PREFIX)
                }
                if failed_ids:
                    filtered = [
                        b
                        for b in blocks
                        if not (
                            b.tool_call_id in failed_ids
                            and isinstance(getattr(b, "content", None), str)
                            and b.content.startswith(_NO_RETURN_PLACEHOLDER)
                        )
                    ]
                    if len(filtered) != len(blocks):
                        blocks[:] = filtered
            yield result

    async def handle_python_result(original, output, ctx):
        resp = await original(output, ctx)
        data = output.get("data") if isinstance(output, dict) else None
        if (
            isinstance(resp, CallToolResult)
            and isinstance(data, dict)
            and data.get("error")
        ):
            resp.isError = True
        return resp

    def wrap_str_tool(kind: str):
        async def handler(original, self, context, *args, **kwargs):
            result = await original(self, context, *args, **kwargs)
            if not isinstance(result, str):
                return result
            if kind == "shell":
                action = kwargs.get("action")
                if _is_shell_failure_text(result, action=action):
                    return _execution_error_result(result)
            elif kind == "message":
                if _is_message_tool_error(result):
                    return _execution_error_result(result)
            elif _is_fs_or_python_error(result):
                return _execution_error_result(result)
            return result

        return handler

    generation = object()

    def make_classmethod_dispatch(handler_key: str, orig: Any):
        @wraps(orig)
        def wrapper(cls, *args, **kwargs):
            if state["active"] and SETTINGS.enable_structured_tool_errors:
                return state[handler_key](
                    orig.__func__.__get__(None, cls), cls, *args, **kwargs
                )
            return orig(*args, **kwargs)

        return classmethod(wrapper)

    def make_async_dispatch(handler_key: str, orig: Any):
        @wraps(orig)
        async def wrapper(*args, **kwargs):
            if state["active"] and SETTINGS.enable_structured_tool_errors:
                return await state[handler_key](orig, *args, **kwargs)
            return await orig(*args, **kwargs)

        return wrapper

    def make_asyncgen_dispatch(handler_key: str, orig: Any):
        @wraps(orig)
        async def wrapper(*args, **kwargs):
            if state["active"] and SETTINGS.enable_structured_tool_errors:
                async with aclosing(state[handler_key](orig, *args, **kwargs)) as items:
                    async for item in items:
                        yield item
            else:
                async with aclosing(orig(*args, **kwargs)) as items:
                    async for item in items:
                        yield item

        return wrapper

    targets: list[tuple[Any, str, str, Any, str]] = [
        (
            FunctionToolExecutor,
            "_execute_local",
            "execute_local",
            execute_local,
            "cls_asyncgen",
        ),
        (
            ToolLoopAgentRunner,
            "_handle_function_tools",
            "handle_function_tools",
            handle_function_tools,
            "asyncgen",
        ),
        (
            computer_python,
            "handle_result",
            "handle_python_result",
            handle_python_result,
            "async",
        ),
        (SendMessageToUserTool, "call", "msg_call", wrap_str_tool("message"), "async"),
        (
            computer_python.PythonTool,
            "call",
            "py_call",
            wrap_str_tool("fs_py"),
            "async",
        ),
        (
            computer_python.LocalPythonTool,
            "call",
            "lpy_call",
            wrap_str_tool("fs_py"),
            "async",
        ),
        (
            computer_shell.ExecuteShellTool,
            "call",
            "sh_call",
            wrap_str_tool("shell"),
            "async",
        ),
        (
            computer_shell.ShellSessionTool,
            "call",
            "shs_call",
            wrap_str_tool("shell"),
            "async",
        ),
        (computer_fs.FileReadTool, "call", "fr_call", wrap_str_tool("fs_py"), "async"),
        (computer_fs.FileWriteTool, "call", "fw_call", wrap_str_tool("fs_py"), "async"),
        (computer_fs.FileEditTool, "call", "fe_call", wrap_str_tool("fs_py"), "async"),
        (computer_fs.GrepTool, "call", "gr_call", wrap_str_tool("fs_py"), "async"),
        (
            computer_fs.FileUploadTool,
            "call",
            "fu_call",
            wrap_str_tool("fs_py"),
            "async",
        ),
        (
            computer_fs.FileDownloadTool,
            "call",
            "fd_call",
            wrap_str_tool("fs_py"),
            "async",
        ),
    ]

    handlers: dict[str, Any] = {"active": True, "generation": generation}
    for _, _, key, fn, _ in targets:
        handlers[key] = fn

    if first_install:
        state.update({**handlers, "active": False})
        installed: list[tuple[Any, str, Any, Any]] = []
        try:
            for target, attr, key, _, mode in targets:
                raw = (
                    target.__dict__.get(attr)
                    if isinstance(target, type)
                    else getattr(target, attr)
                )
                if raw is None:
                    raw = getattr(target, attr)
                if mode == "cls_asyncgen":
                    # Bind classmethod safely at call time.
                    orig_fn = raw.__func__

                    @wraps(orig_fn)
                    async def _cls_wrapper(
                        cls, *args, _orig=orig_fn, _key=key, **kwargs
                    ):
                        if state["active"] and SETTINGS.enable_structured_tool_errors:
                            async with aclosing(
                                state[_key](
                                    lambda *a, **kw: _orig(cls, *a, **kw),
                                    cls,
                                    *args,
                                    **kwargs,
                                )
                            ) as items:
                                async for item in items:
                                    yield item
                        else:
                            async with aclosing(_orig(cls, *args, **kwargs)) as items:
                                async for item in items:
                                    yield item

                    dispatch: Any = classmethod(_cls_wrapper)
                elif mode == "asyncgen":
                    dispatch = make_asyncgen_dispatch(key, raw)
                else:
                    dispatch = make_async_dispatch(key, raw)
                setattr(target, attr, dispatch)
                installed.append((target, attr, raw, dispatch))
            setattr(FunctionToolExecutor, _STATE_ATTR, state)
        except Exception:
            for target, attr, raw, dispatch in reversed(installed):
                cur = (
                    target.__dict__.get(attr)
                    if isinstance(target, type)
                    else getattr(target, attr, None)
                )
                if cur is dispatch:
                    setattr(target, attr, raw)
            raise

    state.update(handlers)

    def remove() -> None:
        if state["generation"] is generation:
            state["active"] = False

    return remove
