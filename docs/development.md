# Development

## Project layout

`main.py` registers `BetterSlackPlugin` and owns its lifecycle and LLM request hook. This hook copies the current Slack tool set before adding the optional data tool. It quotes one page of prior messages only on the first request in a thread with no AstrBot context.

- `runtime.py`: coordinates configuration updates, idempotent hook installation (`configure`), live adapter binding (`initialize`), and clean teardown (`terminate`).
- `config_state.py`: stores active plugin toggles (`SETTINGS`) normalized from AstrBot configuration schemas.
- `slack_markdown.py`: splits long Markdown replies along paragraph and line breaks under Slack's 12,000-character limit while closing and reopening fenced code blocks cleanly.
- `slack_delivery.py` groups text, media and Block Kit components for ordered delivery. Successful posts and media uploads record thread participation for both live events and delayed session sends.
- `slack_stream.py`: manages `SlackMessageStream` (native thread `chat.startStream` / `chat.appendStream` / `chat.stopStream` vs in-place `chat.postMessage` / `chat.update` edits), per-`AsyncWebClient` capability caching, rate-limit backoff, pause flushing, and safe fallback on `no_text` rejections.
- `slack_threads.py` resolves reply destinations from messages and interactions, maps persisted thread IDs back to Slack, and applies thread-specific wake rules.
- `slack_activity.py` associates reactions and native Stop requests with the running turn, and converts configured reactions to ordinary user events.
- `slack_data.py` reads table cells and creates native table and chart blocks alongside portable plain text. Tool output follows AstrBot's caller-owned delivery policy.
- `slack_task_cards.py` manages threaded `plan` progress cards and compact in-place text fallback with isolated 3s timeouts, rate-limit coalescing, single-shot renewal, and cancellation sealing.
- `slack_patch.py`: generation-guarded hooks on `SlackMessageEvent`, `SlackAdapter`, `SlackWebhookClient`, `platform_registry`, and `CONFIG_METADATA_2` (plus `rebind_running_adapters()` for hot-install/unload).
- `pipeline_patch.py` coordinates Slack streaming, task progress and generator cleanup through `present_turn` and `InternalAgentSubStage.process`. Non-streaming turns opt into feedback separately. Elapsed times come from runtime event timestamps.
- `tool_error_patch.py` classifies built-in tool results in `FunctionToolExecutor._execute_local` for Slack events. The Python result hook distinguishes runtime errors from printed text. File reads use the specific diagnostics emitted by AstrBot because a successful read can return an error log. The runner hook removes a redundant delivery placeholder while preserving the signal that ends the turn.

## Settings and example files

`_conf_schema.json` supplies the WebUI defaults. AstrBot retains saved values, including explicit `false`, and fills only missing keys. `PluginSettings` supplies the same defaults for partial configuration dictionaries. `update_settings` converts the reaction rule list into a lookup table.

Keep both default sets, [the default example](../examples/default.json) and the settings tables in both READMEs in sync. [The personal agent example](../examples/agent.json) adds thread isolation, follow-ups, ten messages of history, acknowledgements and native status. Both [default](../examples/slack-default.yaml) and [agent](../examples/slack-agent.yaml) manifests use Socket Mode. They omit reaction read access because both examples leave reaction triggers empty.

`reply_mode=channel` changes the Slack destination while preserving AstrBot's session ID by default. The command aliases require an isolated thread. Task cards require a streaming thread and tool status output. The plugin and platform card switches are combined with logical OR. Leave AstrBot profile preferences and other platforms unchanged.

## Runtime hooks and lifecycle safety

- **Platform scope**. Shared entry points check the execution's `SlackMessageEvent` and pass other platforms through to AstrBot. Tool classes and `Context.send_message` retain their original methods. The Slack adapter checks the active event and destination before inheriting a thread. AstrBot handles session parsing, tracing and history.
- **Generation guards**. Reloading updates handlers and settings on the target class. Only the current generation can deactivate its handlers. Dispatchers stay in place so unloading does not overwrite wrappers installed by other plugins.
- **Hot-rebind on live adapters**: Because `SlackAdapter` captures bound handler methods on `webhook_client.event_handler` and `socket_client.event_handler` during adapter initialization, `rebind_running_adapters()` updates live adapter metadata and client handlers on `initialize()` and restores original `support_streaming_message` flags on `terminate()`.
- **Async generator teardown**. Slack handlers close the upstream generators with `aclosing` when a response is cancelled or fails.
- **Direct delivery**. AstrBot ends a direct-delivery turn on `None`. The Slack executor preserves that signal and reports a failed send once, including when core already supplied the error result.

## Thread routing invariants

The original Slack payload retains its timestamps. The reply destination selects an existing parent or the incoming timestamp according to `reply_mode`. Only an isolated thread gets a new AstrBot session ID. The Slack adapter uses AstrBot's existing per-user ID builder and marks `_session_isolated` only for per-user groups. It leaves the global registry and event bus untouched. Parent overrides or a profile change keep the original session.

The bot joins a thread for follow-ups after sending a reply. The adapter marks follow-up candidates and lets AstrBot match explicit commands first. The Slack listener enables automatic model dispatch only after command matching. Reaction tasks skip prefix parsing, including in DMs.

Each isolated session claims its first history lookup under a session lock. Plugin KV stores a Boolean keyed by the full session origin. A successful reset or new-conversation command records the same marker when AstrBot sets `_clean_group_context_session`, before Slack delivery.

Stop requests match the Slack client, conversation, thread and user. Reactions start a normal event under the reacting user's identity. The Slack request hook adds quoted context as user content and never writes it into the system prompt.

## Local checks

`pyproject.toml` keeps runtime dependencies empty because AstrBot (and `slack-sdk`, `aiohttp`, `fastapi`/`starlette`, `mcp`) is supplied by the host environment.

```sh
uv sync
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run python .github/scripts/release_check.py versions
uv run python .github/scripts/release_check.py notes v1.1.0
```

Run the test suite directly against an unmodified AstrBot checkout:

```sh
PYTHONPATH=/path/to/AstrBot /path/to/AstrBot/.venv/bin/pytest tests/ -q
```

- `tests/conftest.py` loads the plugin via an autouse fixture and calls `runtime.terminate()` after every test against unmodified AstrBot modules.
- `uv run mypy` checks `main.py` and the entire `src/` package. The host supplies the AstrBot and Slack SDK imports.

## CI and releases

- **CI** (`.github/workflows/test.yml`): runs formatting, lint, `mypy`, and version-consistency checks on the plugin environment, and runs `pytest` against AstrBot `master` (plus weekly against the latest tagged AstrBot release).
- **Releases** (`.github/workflows/release.yml`): triggered by pushing a `vX.Y.Z` tag. Validates tag vs `metadata.yaml`, verifies all 10 version references with `.github/scripts/release_check.py versions`, extracts the matching section from `CHANGELOG.md`, and packages the plugin, guides and examples per `.gitattributes`.
