<h1 align="center">Better Slack</h1>

<p align="center">
  Native Markdown rendering, fence-safe splitting, progressive streaming, optional task progress cards, and event deduplication for Slack in AstrBot—no core fork required.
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
  <a href="#native-markdown-and-smart-splitting">Markdown</a> ·
  <a href="#progressive-streaming">Streaming</a> ·
  <a href="#task-progress-cards">Task Cards</a> ·
  <a href="#event-deduplication-and-tool-errors">Dedup & Errors</a> ·
  <a href="#plugin-settings">Settings</a> ·
  <a href="#faq">FAQ</a>
</p>

---

Supports both **Socket Mode** and **Webhook Mode**, and requires **AstrBot 4.30.0+**. Changes apply live without modifying AstrBot core files and revert cleanly when disabled or uninstalled.

## Before vs After

| Area | Built-in Slack Adapter | Better Slack |
| --- | --- | --- |
| **Markdown formatting** | Plain `mrkdwn` sections; headings and nested lists lose structure | Native Markdown blocks preserving nested lists, quotes, links, and `@` mentions |
| **Long replies & code fences** | Fails block validation or truncates long replies | Splits at paragraph/line boundaries under 12,000 chars and reopens split code fences |
| **Reply delivery** | Waits until generation finishes before posting | Native streaming inside threads; automatic in-place edits in channels and fallback workspaces |
| **Tool progress** | No status updates during multi-step tool execution | Optional live task progress cards with compact text checklist fallback |
| **Duplicate deliveries** | 3-second webhook retries or concurrent events trigger double replies | Unified event deduplication across Webhook and Socket Mode with retry-safe unlock on failure |
| **Tool error reporting** | Failed image sends or built-in tool errors look like plain strings | Structured error flags ensure both the model and progress cards see real failures |

## Quick start

### Installation

1. Install this repository from **Plugins → Install Plugin** in AstrBot WebUI, or place it under `data/plugins/astrbot_plugin_better_slack`.
2. Enable the plugin—**no AstrBot restart needed**. Already-running Slack adapters upgrade immediately.
3. For progressive replies, verify that **Streaming Response (`streaming_response`)** is enabled in AstrBot's conversation settings.

### Enabling task progress cards (optional)

Task progress cards are off by default and appear inside threaded streaming replies. Enable them in either place:

- **Plugin settings (recommended)**: turn on **Enable Slack task progress cards (`native_task_cards`)** and reload the plugin; or
- **Slack platform settings**: enable **Slack task progress cards**.

> [!NOTE]
> Workspaces that support Slack native task cards display collapsible progress cards; otherwise Better Slack updates one compact text progress message in place without delaying the reply.

<details>
<summary>Slack App scopes and workspace compatibility</summary>

| Feature set | Required Slack scopes / conditions | Notes |
| --- | --- | --- |
| Native Markdown, splitting, channel edit streaming, dedup | Standard bot scopes (`chat:write`, etc.) | **Works on Slack Free workspaces out of the box**; no paid Slack plan required |
| Native thread streaming | Slack Agents & AI Apps + `chat:write` + thread reply | Automatically caches unsupported workspaces and switches to in-place message edits |
| Native task progress cards | Workspace support for `plan` task cards + thread reply | Automatically falls back to one in-place text checklist when declined |

</details>

## Native Markdown and smart splitting

- **Faithful formatting**: Sends responses with native Slack Markdown formatting, preserving nested bullet and numbered lists, blockquotes, inline code, links, and user mentions.
- **Fence-safe 12,000-character splitting**: Splits oversized answers and code blocks along paragraph or line breaks under Slack's 12,000-character limit. When a fenced code block spans messages, it closes cleanly at the end of one chunk and reopens with its language tag and indentation intact in the next.
- **Mixed media & safe fallbacks**: Interleaves text and images in their original component order. Only chunks rejected as empty rendered text (`no_text`) fall back to plain text; network timeouts or ambiguous failures are never blindly resent.

## Progressive streaming

- **Native thread streams + channel edits**: Streams chunks natively inside Slack threads and switches seamlessly to posting and updating one Markdown message in place for top-level channel messages or workspaces without native streaming.
- **Idle flushes & ordering guarantees**: Flushes paused generation every 1.5 seconds (such as while waiting on a tool call). Before a tool posts media or direct messages, Better Slack seals the active text stream, preserves thread routing, and starts a clean segment afterward so messages never appear out of order or leak into the main channel.

## Task progress cards

- **Live tool status**: Displays per-tool progress (`in_progress`, `complete`, or failed) inside threaded replies without cluttering conversation trace summaries.
- **Answer delivery always comes first**:
  - Each progress API call has an isolated 3-second timeout with retries disabled; rate limits or transient timeouts are coalesced or skipped and never block tools or suppress final answers;
  - Expired streams renew automatically once; cancelled or interrupted runs seal unfinished items clearly (`（状态未确认）`);
  - In text fallback mode, older completed items collapse into summary counts once more than 8 tools run.

## Event deduplication and tool errors

- **Unified Webhook & Socket Mode dedup**: Tracks in-flight and recently handled Slack event IDs (up to 10,000 entries, 10-minute retention).
  - Duplicate webhook deliveries arriving while an event is still processing return HTTP `503` so Slack safely retries instead of dropping or duplicating replies;
  - Failed conversions, queue errors, or cancellations release the pending lock immediately so retries can succeed.
- **Structured tool errors**: For tools invoked by Slack messages, marks failed direct message/image sends, `send_message_to_user` failures, and built-in computer tool failures (Shell, Python, file tools) as real tool execution errors so neither the model nor progress cards mistake a failure for success.

## Plugin settings

| Setting | Default | Description |
| --- | --- | --- |
| `enable_progressive_streaming` | `true` | Enable Slack native Markdown rendering, 12,000-char splitting, and progressive streaming. |
| `native_task_cards` | `false` | Show live task progress cards in threaded replies (with automatic text fallback). |
| `enable_event_dedup` | `true` | Deduplicate Slack events across Webhook and Socket Mode deliveries. |
| `enable_structured_tool_errors` | `true` | Report direct-send and built-in computer/message tool failures as structured errors. |

> Reload the plugin after updating any setting.

## FAQ

### Do I need to restart AstrBot after installing, changing settings, or uninstalling?

No. Live Slack adapters are upgraded automatically when the plugin loads, and uninstalling or disabling the plugin restores original upstream AstrBot behavior immediately.

### Can free Slack workspaces still use progressive streaming?

Yes. Only Slack's native thread streaming and `plan` task cards depend on workspace features; on Slack Free workspaces or top-level channels, Better Slack uses standard posting and in-place message edits with native Markdown intact.

### Can Better Slack run alongside AstrBot versions that include core bug fixes?

Yes. Structured error reporting and turn cleanup check whether AstrBot core already handled the error block and avoid emitting duplicates.

## Security, notes, and development

- **Privacy-conscious logging**: Stream recovery and progress-card warnings log sanitized failure reasons without message content or tokens.
- **License & reversibility**: Licensed under [AGPL-3.0](LICENSE); uninstalling cleanly reverts all runtime changes.
- **Architecture & contributor docs**: See the [development guide](https://github.com/wcqqq1214/astrbot_plugin_better_slack/blob/main/docs/development.md) for module layout, runtime hook design, local testing, and release workflows.
