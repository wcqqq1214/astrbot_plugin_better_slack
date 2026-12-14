<h1 align="center">Slack Enhanced (Streaming & Task Cards)</h1>

<p align="center">
  Enhance AstrBot's Slack adapter with native Markdown rendering, progressive streaming, opt-in task progress cards, and event deduplication—no core fork required.
</p>

<p align="center">
  <a href="https://github.com/wcqqq1214/astrbot_plugin_slack_enhanced/releases/tag/v1.0.0"><img src="https://img.shields.io/badge/version-1.0.0-4A154B?style=flat-square&logo=slack&logoColor=white" alt="Version 1.0.0"></a>
  <a href="https://github.com/wcqqq1214/astrbot_plugin_slack_enhanced/actions/workflows/test.yml"><img src="https://img.shields.io/github/actions/workflow/status/wcqqq1214/astrbot_plugin_slack_enhanced/test.yml?branch=main&style=flat-square&logo=githubactions&logoColor=white&label=tests" alt="Tests"></a>
  <a href="https://github.com/AstrBotDevs/AstrBot"><img src="https://img.shields.io/badge/AstrBot-%E2%89%A54.30.0-0EA5E9?style=flat-square" alt="AstrBot ≥ 4.30.0"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-%E2%89%A53.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python ≥ 3.12"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-64748B?style=flat-square" alt="License: AGPL-3.0"></a>
</p>

<p align="center">
  <img src="https://count.getloli.com/get/@astrbot_plugin_slack_enhanced?theme=moebooru" alt="Repository visitor counter">
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <strong>English</strong>
</p>

<p align="center">
  <a href="#quick-start">Quick Start</a> ·
  <a href="#native-markdown-and-progressive-streaming">Markdown & Streaming</a> ·
  <a href="#task-progress-cards">Task Cards</a> ·
  <a href="#event-deduplication-and-structured-errors">Dedup & Errors</a> ·
  <a href="#plugin-settings">Plugin Settings</a> ·
  <a href="#faq">FAQ</a>
</p>

---

An external runtime-patching plugin for AstrBot's built-in Slack adapter (supporting both Socket Mode and Webhook Mode). Once enabled, it automatically upgrades existing and new Slack adapters and cleanly restores upstream AstrBot behavior when disabled or unloaded. Requires **AstrBot 4.30.0+**.

## Quick start

### Installation

1. Install this repository from **Plugins → Install Plugin** in AstrBot WebUI, or place it under `data/plugins/astrbot_plugin_slack_enhanced`.
2. Enable the plugin—running Slack adapters are rebound automatically without restarting AstrBot or patching core files.
3. For progressive streaming replies, make sure **Streaming Response (`streaming_response`)** is enabled in AstrBot's conversation settings.

### Enabling task progress cards (optional)

Task progress cards are opt-in and appear in existing Slack thread replies (`thread_ts`):

- Turn on **Enable Slack task progress cards (`native_task_cards`)** in plugin settings and reload the plugin; or
- Enable `slack_native_task_cards` in your Slack platform configuration.

> [!NOTE]
> Workspaces with Slack streaming/plan card support render native `plan` task cards. When native cards are unsupported, the plugin falls back to updating a single text progress message in place.

## Native Markdown and progressive streaming

- **Native Markdown rendering**: Sends text using Slack's `markdown_text` / `markdown` blocks, preserving nested bullet/numbered lists, inline code, links, and `<@U...>` user mentions without `mrkdwn` mangling.
- **12,000-character fence-safe splitting**: Long replies split at paragraph and line boundaries under Slack's 12,000-character limit. Code fences (` ``` ` / ` ~~~ `) split across messages are closed cleanly and reopened in the next chunk with indentation intact.
- **Mixed media & safe fallbacks**: Interleaves Markdown blocks with uploaded/remote images in original component order. On `no_text` rejections (e.g. a bare `#` heading), only the rejected segment falls back to literal text (`mrkdwn=False`); network timeouts or ambiguous failures never trigger blind retries.
- **Native thread streams + channel edits**:
  - Uses `chat.startStream` / `chat.appendStream` / `chat.stopStream` inside existing threads, caching app-level capability rejections per `AsyncWebClient` and falling back to `chat.postMessage` / `chat.update`.
  - Flushes paused generation every 1.5s, and seals active text streams while preserving thread routing before direct tool messages or media sends.

## Task progress cards

- **Native `plan` cards**: Displays live tool execution status (`in_progress` → `complete` / `error`) inside threaded streaming replies.
- **Isolated from answer delivery**:
  - Progress requests use an isolated 3s timeout with SDK retries disabled. Failures, rate limits, or stalls never block tool execution or suppress the final answer, and logged warnings omit sensitive payload details.
  - Automatically renews expired card streams (`message_not_in_streaming_state`) once, and marks unfinished tasks as unconfirmed on cancellation or interruption.
- **Compact text fallback**: When `task_display_mode="plan"` is rejected, edits one fallback progress message in place and summarizes older items once more than 8 tools run.

## Event deduplication and structured errors

- **Webhook & Socket Mode dedup**: Tracks in-flight and recently seen Slack `event_id` values (up to 10,000 entries, 600s TTL).
  - Duplicate Webhook deliveries while the original event is still processing return HTTP `503` so Slack preserves retries;
  - Failed conversions/enqueues or cancellations release the pending lock so subsequent retries succeed.
- **Structured tool errors**: Converts direct delivery failures (`tool_direct_result`), `send_message_to_user` failures, and common built-in computer tool failures (Shell / Python / FS) into `CallToolResult(isError=True)` so both the model and task progress cards accurately reflect tool failures.

## Plugin settings

| Setting | Default | Description |
| --- | --- | --- |
| `enable_progressive_streaming` | `true` | Enable Slack native Markdown rendering and progressive streaming. |
| `native_task_cards` | `false` | Show opt-in task progress cards in threaded Slack replies (with in-place text fallback). |
| `enable_event_dedup` | `true` | Deduplicate Slack Webhook and Socket Mode `event_id` deliveries. |
| `enable_structured_tool_errors` | `true` | Surface direct-send and computer/message tool failures as structured `isError=True` results. |

> Reload the plugin after changing settings.

## FAQ

### Do I need to restart AstrBot after installing or reloading?

No. On `initialize()`, the plugin automatically rebinds already-running `SlackAdapter` instances, and `terminate()` deactivates all runtime hooks so AstrBot reverts to upstream behavior.

### Why don't top-level channel messages use `chat.startStream`?

Slack's native streaming API requires a thread (`thread_ts`). Top-level channel messages automatically use `chat.postMessage` + `chat.update` in-place Markdown edits for the same progressive experience.

### Why did I get a text progress message instead of a native card?

If the workspace or Slack app lacks native `plan` card support, Slack rejects `task_display_mode="plan"` and the plugin falls back smoothly to editing one text progress message in place without interrupting the reply.

## Development and license

- Lint & type-check: `uv run ruff check . && uv run mypy`
- Integration tests against AstrBot: `PYTHONPATH=/path/to/AstrBot pytest tests/`

Licensed under [AGPL-3.0](LICENSE).
