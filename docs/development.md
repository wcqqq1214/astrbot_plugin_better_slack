# Development

## Project layout

`main.py` holds the AstrBot plugin registration and lifecycle hooks (`BetterSlackPlugin`), delegating all runtime state and patching to `src/`:

- `runtime.py`: coordinates configuration updates, idempotent hook installation (`configure`), live adapter binding (`initialize`), and clean teardown (`terminate`).
- `config_state.py`: stores active plugin toggles (`SETTINGS`) normalized from AstrBot configuration schemas.
- `slack_markdown.py`: splits long Markdown replies along paragraph and line breaks under Slack's 12,000-character limit while closing and reopening fenced code blocks cleanly.
- `slack_stream.py`: manages `SlackMessageStream` (native thread `chat.startStream` / `chat.appendStream` / `chat.stopStream` vs in-place `chat.postMessage` / `chat.update` edits), per-`AsyncWebClient` capability caching, rate-limit backoff, pause flushing, and safe fallback on `no_text` rejections.
- `slack_task_cards.py`: manages opt-in threaded `plan` progress cards and compact in-place text fallback with isolated 3s timeouts, rate-limit coalescing, single-shot renewal, and cancellation sealing.
- `slack_patch.py`: generation-guarded hooks on `SlackMessageEvent`, `SlackAdapter`, `SlackWebhookClient`, `platform_registry`, and `CONFIG_METADATA_2` (plus `rebind_running_adapters()` for hot-install/unload).
- `pipeline_patch.py`: generation-guarded hooks on `present_turn`, `InternalAgentSubStage.process`, and `Context.send_message` to coordinate stream ordering, thread retention, tool progress events, and generator cleanup.
- `tool_error_patch.py`: generation-guarded hooks on `FunctionToolExecutor._execute_local`, `ToolLoopAgentRunner._handle_function_tools`, `SendMessageToUserTool`, and built-in computer tools so execution and direct-delivery errors become structured `CallToolResult(isError=True)` responses.

## Runtime hooks and lifecycle safety

- **Generation guards**: Each hook module stores a state dict on the patched target class (`_STATE_ATTR`) keyed by a per-install `generation` token. Reloading updates active handlers in place; calling a stale `remove()` closure is a no-op, and unloading flips `state["active"] = False` while leaving wrapper chains intact if another plugin also wrapped the same target.
- **Hot-rebind on live adapters**: Because `SlackAdapter` captures bound handler methods on `webhook_client.event_handler` and `socket_client.event_handler` during adapter initialization, `rebind_running_adapters()` updates live adapter metadata and client handlers on `initialize()` and restores original `support_streaming_message` flags on `terminate()`.
- **Async generator teardown**: Wrapper async generators (`present_turn_dispatch`, `internal_process_dispatch`, and tool executor wrappers) wrap inner generators with `async with aclosing(...)` so cancellations and downstream `RespondStage` errors immediately unwind upstream turns and release locks.
- **Coexistence with AstrBot core bug fixes**: `execute_local` tracks `saw_error_result` so if AstrBot core already emits `CallToolResult(isError=True)` before yielding `None`, the plugin does not inject a duplicate error block.

## Local checks

`pyproject.toml` keeps runtime dependencies empty because AstrBot (and `slack-sdk`, `aiohttp`, `fastapi`/`starlette`, `mcp`) is supplied by the host environment.

```sh
uv sync
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run python .github/scripts/release_check.py versions
uv run python .github/scripts/release_check.py notes v1.0.0
```

Run the test suite directly against an unmodified AstrBot checkout:

```sh
PYTHONPATH=/path/to/AstrBot /path/to/AstrBot/.venv/bin/pytest tests/ -q
```

- `tests/conftest.py` loads the plugin via an autouse fixture and calls `runtime.terminate()` after every test against unmodified AstrBot modules.
- `uv run mypy` checks `src/slack_markdown.py`, `src/slack_stream.py`, `src/slack_task_cards.py`, and `src/runtime.py` using `[tool.mypy]` overrides in `pyproject.toml`.

## CI and releases

- **CI** (`.github/workflows/test.yml`): runs formatting, lint, `mypy`, and version-consistency checks on the plugin environment, and runs `pytest` against AstrBot `master` (plus weekly against the latest tagged AstrBot release).
- **Releases** (`.github/workflows/release.yml`): triggered by pushing a `vX.Y.Z` tag. Validates tag vs `metadata.yaml`, verifies all 10 version references with `.github/scripts/release_check.py versions`, extracts the matching section from `CHANGELOG.md`, and packages runtime-only files per `.gitattributes`.
