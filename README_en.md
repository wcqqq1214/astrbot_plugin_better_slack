<h1 align="center">Better Slack</h1>

<p align="center">
  Give each Slack thread its own AstrBot conversation, stream replies, track tool progress and share native tables and charts.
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

## Working in threads

The defaults preserve existing reply behavior. To give each channel question its own conversation, set `reply_mode` to `channel`, enable `thread_sessions` and `thread_followups`, then reload the plugin.

1. Mention the bot in a channel and ask it to explain a log. It starts a thread under your question.
2. Reply with “Show me the fix” in that thread. Follow-ups wake the bot in threads it started or successfully replied to. Scheduled replies in that thread count as participation. A message addressed to someone else does not trigger an automatic follow-up. The plugin treats a bare word such as `stop` as conversation. AstrBot still handles configured wake prefixes and explicit mentions. Each Slack client remembers up to 2,048 recently active threads in memory.
3. Enable `thread_commands` to use `!stats`, `!stop`, `!reset` and `!new` in isolated threads. They show usage, stop the session's work, clear context and start a new conversation respectively. `!model 2` maps to AstrBot's `provider 2`. Built-in permissions still apply. Resetting or replacing a shared group conversation requires an administrator.
4. Enable `agent_status` and subscribe to [`agent_session_stopped`](https://docs.slack.dev/reference/events/agent_session_stopped/) to use Slack's Stop button. Only the initiating user's running turn in that thread receives the stop request. Without the subscription, Slack displays a loading indicator.

### Session scope and history

- Thread isolation changes AstrBot session IDs. Examples are `C123~1712345678.123456` for a channel, `U123_C123~1712345678.123456` for a per-user channel session and `U123_D123~1712345678.123456` for a DM. Initial questions, follow-ups and delayed messages sent by session ID resolve to the same thread. Existing conversations are retained.
- If the parent has session overrides or the new ID would select a different profile, the plugin keeps the original session and skips isolation, history and command aliases. Follow-ups and reaction tasks still use the parent session’s settings and permissions. To isolate a channel with a custom profile, route both `work:GroupMessage:C123` and `work:GroupMessage:C123~*` to it. Allowlist the channel ID or add individual thread origins if using exact session allowlists. Update scheduled jobs targeting thread IDs before uninstalling.
- A positive `thread_history_limit` requests one page of [`conversations.replies`](https://docs.slack.dev/reference/methods/conversations.replies/) when entering an existing thread with no AstrBot context. Only earlier messages are quoted, with up to 1,000 characters each. This sends author IDs and text, potentially including other participants' messages, to the model as quoted user content. Missing access leaves the current request intact.
- The plugin stores a history flag per isolated session without storing message text in the flag. A first request with existing context and a successful `reset` or `new` command also set this flag. Reloading the plugin or restarting AstrBot will not reimport earlier messages for that session.

### Reaction tasks and data

Add one rule per entry to `reaction_triggers`, such as `memo=Turn this reply into three action items`. When a person adds 📝 to the bot's text reply, the task and quoted reply enter the original thread as a request from that person. Bot reactions are ignored. Normal allowlists, permissions and provider wake prefixes still apply.

Enable `native_data_blocks` to read pasted Slack tables as tab-separated rows. Ask a tool-capable model to “Plot this week's daily requests as a bar chart.” The `slack_send_data` tool can send a [sortable table](https://docs.slack.dev/reference/block-kit/blocks/data-table-block/) or a [bar, line, area or pie chart](https://docs.slack.dev/reference/block-kit/blocks/data-visualization-block/) to the current conversation. Explicit block rejections fall back to text. Regular Markdown stays intact.

### Slack App configuration for optional features

| Feature | Bot token scopes | Bot events |
| --- | --- | --- |
| Channel follow-ups | `channels:history` or `groups:history` | [`message.channels`](https://docs.slack.dev/reference/events/message.channels/) or [`message.groups`](https://docs.slack.dev/reference/events/message.groups/) |
| Thread history | `channels:history`, `groups:history`, `im:history` or `mpim:history` for the target conversation | No additional events |
| 👀 and ❌ feedback | [`reactions:write`](https://docs.slack.dev/reference/methods/reactions.add/) | No additional events |
| Reaction tasks | [`reactions:read`](https://docs.slack.dev/reference/methods/reactions.get/) and `users:read` | [`reaction_added`](https://docs.slack.dev/reference/events/reaction_added/) |
| Native status and Stop | [`chat:write`](https://docs.slack.dev/reference/methods/agents.sessions.setStatus/) | `agent_session_stopped` |

Grant only the scopes you use and reinstall the Slack App after adding scopes. Subscribing solely to `app_mention` misses ordinary channel follow-ups.

## Native Markdown and smart splitting

- **Faithful formatting**: Sends responses with native Slack Markdown formatting, preserving nested bullet and numbered lists, blockquotes, inline code, links, and user mentions.
- **Fence-safe 12,000-character splitting**: Splits oversized answers and code blocks along paragraph or line breaks under Slack's 12,000-character limit. When a fenced code block spans messages, it closes cleanly at the end of one chunk and reopens with its language tag and indentation intact in the next.
- **Mixed media & safe fallbacks**: Interleaves text and images in their original component order. Only chunks rejected as empty rendered text (`no_text`) fall back to plain text; network timeouts or ambiguous failures are never blindly resent.

## Progressive streaming

- **Native thread streams + channel edits**: Streams chunks natively inside Slack threads and switches seamlessly to posting and updating one Markdown message in place for top-level channel messages or workspaces without native streaming.
- **Idle flushes & ordering guarantees**: Flushes paused generation every 1.5 seconds (such as while waiting on a tool call). Before a tool posts media or direct messages, Better Slack seals the active text stream, preserves thread routing, and starts a clean segment afterward so messages never appear out of order or leak into the main channel.

## Task progress cards

- Cards show tool names, settled and total counts, and elapsed time. Consecutive calls to the same tool share a row with a count and cumulative duration. A failure stays visible when the next call starts. Arguments and results stay out of progress cards.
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
| `reply_mode` | `follow` | Follow existing threads, start threads in channels with `channel`, or include DMs with `always`. |
| `thread_sessions` | `false` | Isolate conversations and tasks per thread, preserving per-user isolation. |
| `thread_followups` | `false` | Wake on replies in participating channel threads without another mention. |
| `thread_commands` | `false` | Map `!` aliases to built-in commands in isolated threads. |
| `thread_history_limit` | `0` | Quote 0–20 prior messages for isolated threads. Zero disables lookup. |
| `ack_reaction` | `false` | Add 👀 while working, remove it at first reply or completion, and add ❌ on failure. |
| `agent_status` | `false` | Use Slack's native thread processing status and Stop event. |
| `reaction_triggers` | `[]` | Map emoji names to prompts, one entry per rule. |
| `native_data_blocks` | `false` | Read Slack tables and offer a data tool scoped to the current conversation. |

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
