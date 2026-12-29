# Development

## Project layout

AstrBot discovers `BetterSlackPlugin` through its `Star` base class and reads the plugin metadata from `metadata.yaml`. The plugin’s lifecycle and LLM request hook live in `main.py`. This hook copies the current Slack tool set before adding the optional data tool, and quotes one page of prior messages only on the first request in a thread without existing AstrBot context.

- `src/runtime.py`: coordinates configuration updates, idempotent hook installation (`configure`), live adapter binding (`initialize`), and clean teardown (`terminate`).
- `src/config_state.py`: stores live plugin toggles (`SETTINGS`) normalized from AstrBot configuration schemas.
- `src/slack_markdown.py`: splits long Markdown replies along paragraph and line breaks under Slack's 12,000-character limit while closing and reopening fenced code blocks cleanly.
- `src/slack_delivery.py`: groups text, media and Block Kit components for ordered delivery; successful posts and media uploads record thread participation for both live events and delayed session sends.
- `src/slack_stream.py`: manages `SlackMessageStream` (native thread `chat.startStream` / `chat.appendStream` / `chat.stopStream` vs in-place `chat.postMessage` / `chat.update` edits), per-`AsyncWebClient` capability caching, rate-limit backoff, pause flushing, and safe fallback on `no_text` rejections.
- `src/slack_threads.py`: resolves reply destinations from messages and interactions, maps persisted thread IDs back to Slack, and applies thread-specific wake rules.
- `src/slack_activity.py`: associates reactions and native Stop requests with the active turn, and converts configured reactions into ordinary user events.
- `src/slack_data.py`: parses incoming Slack table blocks and creates native table and chart blocks alongside portable plain-text fallbacks under AstrBot's caller-owned delivery policy.
- `src/slack_task_cards.py`: manages threaded `plan` progress cards and compact in-place text fallback with isolated 3s timeouts, rate-limit coalescing, single-shot renewal, and cancellation sealing.
- `src/slack_patch.py`: generation-guarded hooks on `SlackMessageEvent`, `SlackAdapter`, `SlackWebhookClient`, `platform_registry`, and `CONFIG_METADATA_2` (plus `rebind_running_adapters()` for hot-install/unload).
- `src/pipeline_patch.py`: coordinates Slack streaming, task progress, and generator cleanup through `present_turn` and `InternalAgentSubStage.process`; non-streaming turns opt into feedback separately, using runtime event timestamps for elapsed times.
- `src/tool_error_patch.py`: classifies built-in tool results in `FunctionToolExecutor._execute_local` for Slack events, distinguishes Python runtime errors from printed text, avoids false positives on log content starting with `Error:`, and cleans redundant delivery placeholders in `ToolLoopAgentRunner`.

## Settings and example files

`_conf_schema.json` defines the WebUI settings and defaults. AstrBot retains saved values (including explicit `false`) and fills only missing keys. `PluginSettings` provides matching defaults for partial configuration dicts, and `update_settings` parses `reaction_triggers` into a lookup map.

Keep `_conf_schema.json`, `PluginSettings` (`src/config_state.py`), [the default example](../examples/default.json), and both READMEs in sync. The [Socket Mode manifest](../examples/slack-default.yaml) subscribes to app mentions and direct messages; additional scopes and events for optional features are documented in the READMEs.

`reply_mode=channel` routes channel replies into threads while keeping AstrBot's existing session ID unless `thread_sessions=true`. Command aliases apply only in isolated threads. Task cards require a streaming thread and tool status output, combining plugin and platform card flags with logical OR. Other AstrBot profiles and platforms remain untouched.

## Runtime hooks and lifecycle safety

- **Chat events**. Newer Core builds pass `event` to `present_turn`. Only look on the input when that keyword is absent. Pass the original options through to Core and use the same event for Slack streaming and feedback. Both contracts occur under AstrBot 4.30.5. On a hot upgrade from v1.1.2, deactivate the previous dispatcher before installing its replacement.
- **Platform scope**: Shared hooks verify that the active execution belongs to a `SlackMessageEvent` and pass other platforms straight through to AstrBot. Non-Slack methods and `Context.send_message` remain unmodified, while the Slack adapter checks active context and destinations before inheriting a thread.
- **Generation guards**: Reloading updates handlers and settings in place; only the active generation can deactivate its handlers, and outer dispatchers remain in place so unloading does not clobber hooks added by other plugins.
- **Hot-rebind on live adapters**: Because `SlackAdapter` captures bound handler methods on `webhook_client.event_handler` and `socket_client.event_handler` during initialization, `rebind_running_adapters()` updates live adapter metadata and client handlers on `initialize()` and restores original flags on `terminate()`.
- **Async generator teardown**: Wrapper async generators close upstream generators with `aclosing(...)` so cancellations and downstream errors unwind turns immediately without leaking locks.
- **Direct delivery.** After sending a table or chart, `slack_send_data` returns `None` to finish the turn. Pass `final=false` when another action or an explanation should follow. Caller-owned turns still receive prepared content without a Slack post. The executor preserves AstrBot’s direct-delivery signal and reports each delivery error once.
- **Webhook logs.** While the plugin is active, the Slack client logs a receipt in place of the raw webhook payload. The adapter leaves signature warnings and other platforms’ logs unchanged.

## Thread routing invariants

- Incoming Slack payloads preserve original timestamps; destination selection picks an existing parent or the incoming `ts` according to `reply_mode`.
- Only isolated threads (`thread_sessions=true`) receive a thread-scoped AstrBot session ID, reusing AstrBot's per-user ID builder and setting `_session_isolated` only for per-user group isolation without altering the global registry or event bus.
- The bot joins a thread for unmentioned follow-ups only after successfully posting a reply. Explicit command matching runs before automatic wakeups, while reaction triggers skip command prefix parsing (including in DMs).
- Each isolated session claims its first history lookup under a session lock and records a boolean in plugin KV keyed by full session origin; `/reset` or `/new` writes the same marker when `_clean_group_context_session` is set so cleared history is not re-imported on reload.
- Stop requests match client, conversation, thread, and user. Quoted thread history is attached strictly as user content and never injected into the system prompt.

## Local checks

`pyproject.toml` keeps runtime dependencies empty because AstrBot (and `slack-sdk`, `aiohttp`, `fastapi`/`starlette`, `mcp`) is supplied by the host environment.

```sh
uv sync
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run python .github/scripts/release_check.py versions
uv run python .github/scripts/release_check.py notes v1.1.3
```

Run the full test suite against an unmodified AstrBot checkout:

```sh
PYTHONPATH=/path/to/AstrBot /path/to/AstrBot/.venv/bin/pytest tests/ -q
```

- `tests/conftest.py` loads `BetterSlackPlugin` via an autouse fixture and calls `runtime.terminate()` after each test.
- `uv run mypy` type-checks `main.py` and the `src/` package using `[tool.mypy]` overrides in `pyproject.toml`.

## CI and releases

- **CI** (`.github/workflows/test.yml`): runs formatting, lint, `mypy`, and version-consistency checks on the plugin, plus `pytest` against AstrBot `master` (and weekly against the latest tagged AstrBot release).
- **Releases** (`.github/workflows/release.yml`): triggered by pushing a `vX.Y.Z` tag. Validates tag vs `metadata.yaml`, checks version references with `.github/scripts/release_check.py versions`, extracts matching notes from `CHANGELOG.md`, and archives runtime files, guides, and examples per `.gitattributes`.
