<p align="center">
  <img src="logo.png" alt="Better Slack" width="96">
</p>

<h1 align="center">Better Slack</h1>

<p align="center">
  Stream AstrBot replies in Slack threads, track tool progress and share native tables and charts.
</p>

<p align="center">
  <a href="https://github.com/wcqqq1214/astrbot_plugin_better_slack/releases/tag/v1.1.2"><img src="https://img.shields.io/badge/version-1.1.2-4A154B?style=flat-square&logo=slack&logoColor=white" alt="Version 1.1.2"></a>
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
  <a href="#out-of-the-box">Out of the box</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#optional-settings">Optional settings</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="#development-and-license">Development & license</a>
</p>

---

Supports both **Socket Mode** and **Webhook Mode**, and requires **AstrBot 4.30.0+**. No core AstrBot changes needed—upgrades apply live and revert cleanly when disabled or uninstalled.

## Out of the box

- **Native Markdown & safe splitting**: Preserves headings, nested lists, blockquotes and `@` mentions; splits long replies under 12,000 chars along paragraph/line breaks while reopening split code fences cleanly and keeping media order intact.
- **Threaded replies & progressive streaming**: Automatically replies in a thread when `@`-mentioned in channels and directly in DMs; streams natively inside threads and falls back smoothly to in-place edits elsewhere.
- **Task progress cards**: Shows tool names, elapsed timing and progress counts in threads (coalescing repeated tool calls); degrades seamlessly to an in-place text checklist when native cards are unsupported, without ever blocking answers.
- **Native tables & charts**: Converts incoming Slack tables for the model and provides `slack_send_data` (when tool calling is enabled) to post sortable tables plus line, bar, area and pie charts in the active conversation.
- **Unified dedup & accurate error reporting**: Deduplicates Webhook and Socket Mode retries (including both channel and mention deliveries for the same post, releasing failed or cancelled turns for retry) and flags direct-send/tool errors cleanly for the LLM and progress cards.

## Quick start

1. In AstrBot, open **Extensions → Installed → Install Plugin (+)**, upload the plugin ZIP and enable **Better Slack**.
2. Under **Config**, open the profile used by Slack and enable **Streaming Output**; with the built-in agent, also enable **Show Tool Call Information** to display task progress cards.
3. Invite the bot to a channel and try: “`@AstrBot Plot requests by day as a bar chart. Mon 12, Tue 9, Wed 18.`” Charts require a model with tool calling.

By default, threads share the existing AstrBot session; unless unmentioned follow-ups are enabled, mention the bot again to continue in a channel thread.

<details>
<summary>Connecting Slack for the first time?</summary>

1. Open [Slack Apps](https://api.slack.com/apps), choose **Create New App → From a manifest**, select a workspace and paste the [default YAML](examples/slack-default.yaml).
2. Under **Basic Information → App-Level Tokens**, create an app token with `connections:write`. Under **OAuth & Permissions**, install the app and copy the Bot User OAuth Token.
3. Add a Slack bot in AstrBot, select Socket Mode, enter `xapp-…` in `app_token` and `xoxb-…` in `bot_token`.

Existing Slack bots can keep using Socket Mode or webhooks without recreating the app.

</details>

## Optional settings

Open **Extensions → Installed → Better Slack → Configure**. Saved changes apply automatically ([view all defaults](examples/default.json)).

| Goal | Plugin setting | Additional Slack scope or event |
| --- | --- | --- |
| Follow existing threads only (no auto-threading) | `reply_mode=follow` | None |
| Give each thread its own conversation history | `thread_sessions=true` | None |
| Follow up without a mention in threads the bot joined | `thread_followups=true` | Channel `message` events (see below) |
| Quote prior thread messages on first entry | Enable `thread_sessions` and set `thread_history_limit` (1–20) | The conversation’s `*:history` scope |
| Show 👀 while working and ❌ on failure | `ack_reaction=true` | `reactions:write` |
| Show processing status and a Stop button | `agent_status=true` | Subscribe to `agent_session_stopped` |
| React with 📝 on a bot reply to trigger a task | Add `memo=Summarize this reply` to `reaction_triggers` | `reactions:read` and `reaction_added` |

- **Channel subscriptions & commands**: Unmentioned follow-ups and standalone channel commands require `message.channels` (`channels:history`) for public channels or `message.groups` (`groups:history`) for private channels (reinstall the app after adding scopes). Isolated threads support `!stop`, `!reset`, `!new`, `!stats` and `!model` with standard AstrBot permissions.
- **Session IDs & history privacy**: Enabling `thread_sessions` creates per-thread AstrBot session IDs—update any routes or allowlists matching full session IDs accordingly. Thread history quoting is off by default; when enabled, first entry may send other participants’ messages and author IDs to the model.
- **Disabling task cards**: To turn task cards off completely, set `native_task_cards` to `false` in Better Slack and ensure task progress cards are also off in your Slack platform config.

## FAQ

### Does Better Slack work on Slack Free workspaces?

Yes. Native Markdown rendering, long-message splitting, in-place channel streaming, event deduplication and native tables/charts all work on Slack Free workspaces. Workspaces without native thread streaming or `plan` cards automatically fall back to in-place message edits.

### Do I need to restart AstrBot after changing settings, upgrading or uninstalling?

No. Configuration saves and reloads apply immediately. Upgrading from `1.0.0` preserves existing settings, and uninstalling or disabling the plugin restores AstrBot’s original Slack behavior cleanly.

### Do existing Slack bots need a new Slack app?

No. Existing Socket Mode or webhook bots work as-is with the default features; additional scopes or event subscriptions are only needed for opt-in features such as unmentioned follow-ups, ack reactions, native Stop or history quoting.

## Development and license

- Architecture, hook lifecycle, local checks and release workflow: [Development guide](docs/development.md) · Release notes: [CHANGELOG](CHANGELOG.md)
- Licensed under [AGPL-3.0](LICENSE).
