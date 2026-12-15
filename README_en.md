<h1 align="center">Better Slack</h1>

<p align="center">
  Stream AstrBot replies in Slack threads, track tool progress and share native tables and charts.
</p>

<p align="center">
  <a href="https://github.com/wcqqq1214/astrbot_plugin_better_slack/releases/tag/v1.1.0"><img src="https://img.shields.io/badge/version-1.1.0-4A154B?style=flat-square&logo=slack&logoColor=white" alt="Version 1.1.0"></a>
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

## Quick start

1. In AstrBot, open **Extensions → Installed → Install Plugin (+)**, upload the plugin ZIP and enable Better Slack.
2. Under **Config**, select the profile used by Slack and enable **Streaming Output**. With the built-in agent, also enable **Show Tool Call Information** to see task progress.
3. Invite the bot to a channel and try “@AstrBot Plot requests by day as a bar chart. Mon 12, Tue 9, Wed 18.” Charts require a model that supports tool calls.

By default, the bot replies to channel mentions in a thread and answers DMs directly. Threads share the existing AstrBot session. Mention the bot again to follow up in a channel thread.

<details>
<summary>Connecting Slack for the first time?</summary>

1. Go to [Slack Apps](https://api.slack.com/apps), select **Create New App → From a manifest**, choose a workspace and paste the [default YAML](examples/slack-default.yaml).
2. Under **Basic Information → App-Level Tokens**, create an app token with `connections:write`. Under **OAuth & Permissions**, install the app and copy the Bot User OAuth Token.
3. Add a Slack bot in AstrBot, choose Socket Mode, enter `xapp-…` in `app_token` and `xoxb-…` in `bot_token`.

Existing Slack bots can keep using Socket Mode or webhooks.

</details>

## Optional settings

Open **Extensions → Installed → Better Slack → Configure**. Saving applies changes automatically. [View all defaults](examples/default.json)

| Goal | Plugin setting | Additional Slack scope or event |
| --- | --- | --- |
| Follow existing threads only | `reply_mode=follow` | None |
| Separate conversations by thread | `thread_sessions=true` | None |
| Follow up without a mention in threads the bot joined | `thread_followups=true` | Channel message events, detailed below |
| Quote history on first joining a thread | Enable thread isolation and set `thread_history_limit` to 1–20 | The conversation’s `*:history` scope |
| Show 👀 while working and ❌ on failure | `ack_reaction=true` | `reactions:write` |
| Show processing status and a Stop button | `agent_status=true` | Subscribe to `agent_session_stopped` |
| Add 📝 to a bot reply to summarize it | Add `memo=Summarize this reply` to `reaction_triggers` | `reactions:read` and `reaction_added` |

Isolated threads support `!stop`, `!reset`, `!new`, `!stats` and `!model` with standard AstrBot permissions. For unmentioned follow-ups and standalone channel commands, subscribe to `message.channels` (`channels:history`) for public channels or `message.groups` (`groups:history`) for private channels. Reinstall the app after adding scopes.

History is off by default. Enabling it may send other participants’ messages and author IDs to the model.
