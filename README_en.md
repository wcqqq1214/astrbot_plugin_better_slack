<h1 align="center">Better Slack</h1>

<p align="center">
  Upgrade AstrBot's built-in Slack experience without forking core: native Markdown rendering, fence-safe splitting, progressive streaming, opt-in task progress cards, event deduplication, and structured tool errors.
</p>

<p align="center">
  <a href="https://github.com/wcqqq1214/astrbot_plugin_better_slack/releases/tag/v1.0.0"><img src="https://img.shields.io/badge/version-1.0.0-4A154B?style=flat-square&logo=slack&logoColor=white" alt="Version 1.0.0"></a>
  <a href="https://github.com/wcqqq1214/astrbot_plugin_better_slack/actions/workflows/test.yml"><img src="https://img.shields.io/github/actions/workflow/status/wcqqq1214/astrbot_plugin_better_slack/test.yml?branch=main&style=flat-square&logo=githubactions&logoColor=white&label=tests" alt="Tests"></a>
  <a href="https://github.com/AstrBotDevs/AstrBot"><img src="https://img.shields.io/badge/AstrBot-%E2%89%A54.30.0-0EA5E9?style=flat-square" alt="AstrBot ≥ 4.30.0"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-%E2%89%A53.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python ≥ 3.12"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-64748B?style=flat-square" alt="License: AGPL-3.0"></a>
</p>

<p align="center">
  <img src="https://count.getloli.com/get/@astrbot_plugin_better_slack?theme=moebooru" alt="Repository visitor counter">
</p>

<p align="center">
  <a href="README.md">简体中文</a> · <strong>English</strong>
</p>

<p align="center">
  <a href="#before-vs-after">Before vs After</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="#native-markdown-and-progressive-streaming">Markdown & Streaming</a> ·
  <a href="#task-progress-cards">Task Cards</a> ·
  <a href="#event-deduplication-and-structured-errors">Dedup & Errors</a> ·
  <a href="#plugin-settings">Plugin Settings</a> ·
  <a href="#security-compatibility-and-notes">Security & Notes</a>
</p>

---

Better Slack is a runtime-patching plugin for **AstrBot ≥ 4.30.0** supporting both **Socket Mode** and **Webhook Mode**. Once enabled, it hot-rebinds live Slack adapters as well as newly created instances, and cleanly restores upstream AstrBot behavior when disabled or unloaded.

## Before vs After

| Capability | Built-in Slack Adapter | Better Slack |
| --- | --- | --- |
| **Markdown rendering** | Uses `section.mrkdwn`; nested lists and standard Markdown often lose structure | Native `markdown_text` / `markdown` blocks preserving nested lists, quotes, links, and `<@U...>` mentions |
| **Long replies & code fences** | Fails with `invalid_blocks` or truncates past ~3,000 chars | Paragraph/line-aware splitting under 12,000 chars; split code fences close cleanly and reopen next chunk |
| **Streaming delivery** | Streaming disabled (`support_streaming_message=False`); waits for full response | Native `chat.startStream` in threads; `chat.update` in-place edits for top-level channel messages and fallback workspaces |
| **Tool progress visibility** | No progress indicator during multi-step tool runs | Opt-in `native_task_cards` (`plan` cards) with automatic compact text fallback; isolated from answer delivery |
| **Duplicate delivery protection** | Slack 3s retry or concurrent events trigger duplicate replies | Unified `event_id` deduplication across Webhook & Socket Mode (`503` while in flight, lock release on failure) |
| **Tool failure accuracy** | Direct send or computer-tool failures often look like plain strings, misleading the model | Converts failures into `CallToolResult(isError=True)` so both the LLM and task cards reflect real status |

## Quick start

### 1. Installation

1. Install this repository from **Plugins → Install Plugin** in AstrBot WebUI, or place it under `data/plugins/astrbot_plugin_better_slack`.
2. Enable the plugin—no core edits or AstrBot restart required; already-running Slack adapters are upgraded immediately.
3. For progressive streaming replies, make sure **Streaming Response (`streaming_response`)** is enabled in AstrBot's conversation settings.

### 2. Enabling task progress cards (optional)

Task progress cards are opt-in and appear inside existing Slack thread replies (`thread_ts`):

- **Plugin settings (recommended)**: enable **Enable Slack task progress cards (`native_task_cards`)** and reload the plugin; or
- **Platform config**: enable `slack_native_task_cards` in your Slack platform settings.

> [!NOTE]
> Workspaces with Slack streaming/plan card permissions render native `plan` cards. When native cards are declined by the workspace, Better Slack automatically switches to updating one compact text progress message in place without delaying the reply.

<details>
<summary>Slack App scopes and workspace compatibility</summary>

| Feature | Required Slack permissions / conditions | Notes |
| --- | --- | --- |
| Native Markdown, splitting, channel in-place streaming, dedup | Standard bot scopes (`chat:write`, etc.) | **Works on Slack Free workspaces out of the box**; no paid Slack plan required |
| Native thread streams (`chat.startStream`) | Slack Agents & AI Apps + `chat:write` + existing `thread_ts` | Unsupported capability errors are cached per `AsyncWebClient` and automatically fall back to `chat.update` edits |
| Native `plan` task progress cards | Workspace support for `task_display_mode="plan"` + existing `thread_ts` | Smoothly degrades to one in-place `chat.update` text checklist if rejected |

</details>

## Native Markdown and progressive streaming

- **Native Markdown semantics**: Sends replies via `markdown_text` and `markdown` blocks, preserving nested bullet/numbered lists, blockquotes, inline code, links, and `<@U...>` user mentions.
- **Fence-safe 12,000-character splitting**: Splits long text and code at paragraph and newline boundaries under Slack's 12,000-character limit. Code fences (` ``` ` / ` ~~~ `) split across messages are closed at the end of a chunk and reopened in the next with indentation intact.
- **Safe fallbacks only**: Interleaves Markdown blocks with images in original order. On Slack `no_text` rejections (e.g., an empty `#` heading), only the rejected chunk falls back to literal text (`mrkdwn=False`); network timeouts or ambiguous failures never trigger blind resends.
- **Stream & tool ordering**:
  - Flushes paused generation every `1.5s`;
  - Seals active text streams under a lock and preserves `thread_ts` before `send_message_to_user` or direct media sends, then resumes cleanly afterwards.

## Task progress cards

- **Live `plan` status tracking**: Renders an `AstrBot 工具进度` card in threaded streaming replies, updating each tool from `in_progress` to `complete` or `error` while excluding internal progress frames from conversation trace outlines.
- **Isolated from answer delivery**:
  - Progress API requests use a dedicated **3s timeout** with SDK retries disabled; failures, rate limits, or timeouts are coalesced/skipped with sanitized warnings and never block tool execution or suppress final answers.
  - Expired streams (`message_not_in_streaming_state`) renew automatically once; cancelled or interrupted turns seal unfinished items cleanly (`（状态未确认）`).
  - Text fallback compacts older completed items into summary counts once more than 8 tools execute.

## Event deduplication and structured errors

- **Webhook & Socket Mode dedup**: Tracks in-flight and recently seen Slack `event_id` values (up to 10,000 entries, 600s TTL).
  - Duplicate Webhook deliveries while the original event is still converting/enqueueing return HTTP `503` so Slack preserves retries;
  - Failed conversions/enqueues or cancellations release the pending lock immediately so retries are not dropped.
- **Structured tool errors (`isError=True`)**: Converts direct delivery failures (`tool_direct_result`), `send_message_to_user` failures, and built-in computer tool failures (Shell / Python / FS) into `CallToolResult(isError=True)`, preventing bogus success placeholders and keeping both the model and task cards accurate.

## Plugin settings

| Setting | Default | Description |
| --- | --- | --- |
| `enable_progressive_streaming` | `true` | Enable Slack native Markdown rendering, 12k splitting, and progressive streaming. |
| `native_task_cards` | `false` | Show opt-in task progress cards in threaded Slack replies (with text fallback). |
| `enable_event_dedup` | `true` | Deduplicate Slack Webhook and Socket Mode `event_id` deliveries. |
| `enable_structured_tool_errors` | `true` | Surface direct-send and computer/message tool failures as structured `isError=True` results. |

> Reload the plugin after updating settings.

## FAQ

### Do I need to restart AstrBot after hot-installing, changing settings, or uninstalling?

No. `initialize()` automatically rebinds live `SlackAdapter` instances, and `terminate()` deactivates all runtime hooks and restores original `support_streaming_message` flags and event handlers.

### Why don't top-level channel messages use `chat.startStream`?

Slack's native streaming API requires a thread (`thread_ts`). Top-level channel messages automatically use `chat.postMessage` + `chat.update` in-place Markdown edits for the same progressive output experience.

### Can Better Slack coexist with upstream AstrBot core bug fixes?

Yes. Hooks such as direct-send failure reporting, `present_turn` cleanup, and `tool_loop_agent_runner` coordination check whether AstrBot core already emitted a structured error and avoid duplicate error blocks.

## Security, compatibility, and notes

- **Generation-guarded lifecycle**: Every runtime patch tracks an installation generation so reloading or uninstalling Better Slack only deactivates its own hooks cleanly.
- **Async generator cleanup**: Wrapped generators (`present_turn`, `InternalAgentSubStage.process`, tool streams) use `async with aclosing(...)` so cancellations and downstream errors release turn locks without leaks.
- **Sanitized logging**: Task card and stream recovery warnings omit user message contents and credentials.
- **Development & verification**:
  - Lint & type-check: `uv run ruff check . && uv run mypy`
  - Integration tests against unmodified AstrBot: `PYTHONPATH=/path/to/AstrBot pytest tests/`

Licensed under [AGPL-3.0](LICENSE).
