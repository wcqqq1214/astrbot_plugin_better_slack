<h1 align="center">Better Slack</h1>

<p align="center">
  Reply in Slack threads, stream answers, show tool progress and share tables and charts from AstrBot.
</p>

<p align="center">
  <a href="https://github.com/wcqqq1214/astrbot_plugin_better_slack/releases/tag/v1.1.0"><img src="https://img.shields.io/badge/version-1.1.0-4A154B?style=flat-square&logo=slack&logoColor=white" alt="Version 1.1.0"></a>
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
  <a href="#quick-start">Quick start</a> ·
  <a href="#choose-a-setup">Choose a setup</a> ·
  <a href="#connect-slack">Connect Slack</a> ·
  <a href="#adapter-comparison">Comparison</a> ·
  <a href="#plugin-settings">Settings</a> ·
  <a href="#troubleshooting">Troubleshooting</a>
</p>

Better Slack extends the Slack adapter built into AstrBot. It supports **Socket Mode** and **webhooks** on AstrBot 4.30.0+ with Python 3.12+. Enabling the plugin updates running Slack instances. Disabling or uninstalling it restores the built-in behavior. No AstrBot source changes are required.

## Quick start

Already using Slack with AstrBot? Start here. For a new bot, [connect Slack](#connect-slack) first.

1. In the AstrBot WebUI, open **Extensions → Installed → Install Plugin (+)**. Enter `https://github.com/wcqqq1214/astrbot_plugin_better_slack` or upload the release ZIP. Enable Better Slack.
2. Go to **Extensions → Installed → Better Slack → Configure** to change the plugin settings. Saving reloads the plugin automatically. If your profile restricts the plugins it uses, add Better Slack to its list.
3. Under **Config**, select the profile used by Slack. Search for **Streaming Output** (`streaming_response`) and turn it on for live replies. With the built-in AstrBot agent, also enable **Show Tool Call Information** (`show_tool_use_status`) for progress in streaming threads. AstrBot 4.30.4 defaults both settings to off. Use a dedicated Slack profile to keep these changes local to Slack.
4. Invite the bot to a channel and ask “@AstrBot Plot requests by day as a bar chart. Mon 12, Tue 9, Wed 18.” The reply opens a thread under the question. A model with tool support can send the chart using `slack_send_data`. Direct messages stay at the top level by default.

> [!IMPORTANT]
> **Upgrading** preserves saved values and fills in missing keys. If you used the 1.0.0 defaults, `native_task_cards` stays off and the new `reply_mode` starts at `channel`. Choose `follow` to keep top-level channel replies. If you already saved all 13 settings on a development build, they stay as saved. Compare them with the [new defaults](examples/default.json) to adopt the full setup.

## Choose a setup

| Setup | Best for | Plugin settings | Slack app manifest |
| --- | --- | --- | --- |
| **A · Default** | Shared channels. Mention the bot to get a threaded reply in the existing AstrBot session. | [default.json](examples/default.json) | [slack-default.yaml](examples/slack-default.yaml) |
| **B · Personal agent** | A conversation per thread, follow-ups without a mention, quoted history, activity feedback and a Stop button. | [agent.json](examples/agent.json) | [slack-agent.yaml](examples/slack-agent.yaml) |

**To switch from A to B**, turn on `thread_sessions`, `thread_followups`, `ack_reaction` and `agent_status`, set `thread_history_limit` to `10` and add the Slack scopes and events below. Neither setup assigns tasks to reactions.

Setup B receives ordinary messages in channels the bot has joined. When the bot first joins an existing discussion, it can send the model up to 10 prior messages with author IDs, including messages written by other people. For separate conversations alone, turn on `thread_sessions` and leave the history limit at `0`.

The JSON files list all 13 plugin settings. Use them as a reference in the WebUI or merge the desired fields into `data/config/astrbot_plugin_better_slack_config.json` and reload the plugin. Use the YAML files in Slack. Enter tokens only in AstrBot’s Slack bot settings.

## Connect Slack

### Create a new app

1. In [Slack Apps](https://api.slack.com/apps), select **Create New App → From a manifest** and choose a workspace. Switch to YAML and paste one complete [manifest](https://docs.slack.dev/reference/app-manifest/) from the table above. Both templates use [Socket Mode](https://docs.slack.dev/apis/events-api/using-socket-mode/).
2. Under **Basic Information → App-Level Tokens**, generate an app-level token (`xapp-…`) with [`connections:write`](https://docs.slack.dev/reference/scopes/connections.write/). Under **OAuth & Permissions**, install the app to your workspace and copy the **Bot User OAuth Token** (`xoxb-…`).
3. Add a Slack bot in AstrBot. Choose `socket` mode and enter `xoxb-…` as `bot_token` and `xapp-…` as `app_token`. Save and enable the bot, then invite it to the target channel.
4. For B, enable the corresponding plugin settings as well. Slack permissions and plugin options are configured separately.

**For webhooks**, turn off Socket Mode in Slack. Set AstrBot to `webhook` mode and enter `bot_token` and `signing_secret`. Use the same public HTTPS callback URL for **Event Subscriptions** and **Interactivity & Shortcuts**. Use the URL provided by AstrBot for unified webhooks. The standalone server defaults to `/astrbot-slack-webhook/callback`.

### Extend an existing app

Preserve your app’s existing manifest. Add only the required entries under **OAuth & Permissions → Bot Token Scopes** and **Event Subscriptions → Subscribe to bot events**. Reinstall the app to the workspace after adding scopes.

| Feature | Bot Token Scopes | Bot Events |
| --- | --- | --- |
| A · Mentions and posting | `app_mentions:read`, `chat:write`, `channels:read`, `groups:read`, `users:read` | `app_mention` |
| A · Direct messages and files | `im:read`, `im:history`, `im:write`, `files:read`, `files:write` | `message.im` |
| B · Public channel follow-ups and commands | `channels:history` | [`message.channels`](https://docs.slack.dev/reference/events/message.channels/) |
| B · Private channel follow-ups and commands | `groups:history` | [`message.groups`](https://docs.slack.dev/reference/events/message.groups/) |
| B · 👀 and ❌ feedback | [`reactions:write`](https://docs.slack.dev/reference/methods/reactions.add/) | No extra event |
| B · Native status and Stop | [`chat:write`](https://docs.slack.dev/reference/methods/agents.sessions.setStatus/) | [`agent_session_stopped`](https://docs.slack.dev/reference/events/agent_session_stopped/) |
| Optional · Reaction tasks | [`reactions:read`](https://docs.slack.dev/reference/methods/reactions.get/) and `users:read` | [`reaction_added`](https://docs.slack.dev/reference/events/reaction_added/) |

[Thread history](https://docs.slack.dev/reference/methods/conversations.replies/) uses the `*:history` scope for the conversation type and needs no extra event. Limit the scopes to the channel types you use. A subscription to `app_mention` alone misses ordinary channel replies and standalone commands such as `!stats`.

## Adapter comparison

The baseline is the [Slack adapter in AstrBot 4.30.4](https://github.com/AstrBotDevs/AstrBot/tree/v4.30.4/astrbot/core/platform/sources/slack) and its [agent output handling](https://github.com/AstrBotDevs/AstrBot/blob/v4.30.4/astrbot/core/agent_output.py). Both support Socket Mode, webhooks, images, files, audio and buttons. Features may differ in other AstrBot versions.

| Area | AstrBot 4.30.4 | Better Slack |
| --- | --- | --- |
| Formatting and long code | Slack `mrkdwn` text blocks. | Native Markdown split at paragraph and line boundaries, with up to 12,000 characters per part and code fences carried across parts. |
| Reply destination | Ordinary replies go to the conversation without a thread timestamp. | Follows threads and can start new ones. Attachments and direct tool sends follow the reply destination. |
| Sessions and wake rules | AstrBot platform, user isolation and wake settings. | Optional per-thread sessions, follow-ups without mentions, quoted history and `!` commands. |
| Streaming | Buffered or segmented output, depending on policy. | Native thread streams and in-place updates for top-level replies or unavailable streams. |
| Tool progress | Optional tool names and result previews. | Thread progress cards with counts, elapsed time and failure status. |
| Tables and charts | Regular messages. | Table input and a Slack-only tool for sortable tables and four chart types. |
| Agent feedback | Standard AstrBot messages and commands. | Optional reactions, native activity status, Stop and reaction tasks. |
| Duplicate delivery | No shared deduplication across mentions and channel messages. | Deduplicates event IDs and handles `app_mention` and `message` for the same post once. |
| Tool failures | Some failures arrive as ordinary text. | Marks failed direct image and message sends and common built-in tool failures for the model and task cards. |

## Plugin settings

| Key | Fresh install | Behavior |
| --- | --- | --- |
| `enable_progressive_streaming` | `true` | Enables Markdown, splitting and live updates. AstrBot also controls streaming. |
| `native_task_cards` | `true` | Shows tool progress in streaming threads, with a text checklist when native cards are unavailable. |
| `enable_event_dedup` | `true` | Deduplicates Socket Mode and webhook events. |
| `enable_structured_tool_errors` | `true` | Marks tool failures on Slack requests. |
| `reply_mode` | `channel` | `channel` starts threads in channels, `follow` follows existing threads only and `always` also starts threads in DMs. |
| `thread_sessions` | `false` | Separates conversations and tasks by thread, preserving per-user isolation. |
| `thread_followups` | `false` | Accepts follow-ups without a mention in channel threads the bot started or replied to successfully. |
| `thread_commands` | `true` | Accepts command aliases only in isolated threads with `thread_sessions` enabled. |
| `thread_history_limit` | `0` | Quotes up to 20 prior messages once per isolated thread session. Zero disables history. |
| `ack_reaction` | `false` | Adds 👀 at the start, removes it on the first reply or completion, and adds ❌ on failure. |
| `agent_status` | `false` | Displays native status in threads. Subscribe to the Stop event so the requester can stop their own task. |
| `native_data_blocks` | `true` | Reads incoming tables as text and offers `slack_send_data`. |
| `reaction_triggers` | `[]` | One `emoji=task` per entry. Empty disables reaction tasks. |

### Work in a thread

With setup B, ask “@AstrBot Analyze this log” in a channel. After the bot replies, ask “How do I fix it?” in the thread. Plain `stop` is conversation text. Use `!stop` for the command. AstrBot still handles explicit prefixes and mentions. The bot stays out of replies that mention only other people.

- **Commands** — `!stats` shows usage, `!stop` stops the session task, `!reset` clears context, `!new` starts a conversation and `!model 2` maps to `provider 2`. Built-in permissions apply. Shared group resets and new conversations still require an administrator.
- **Reaction tasks** — Add `memo=Turn this reply into three action items` to `reaction_triggers`. When someone adds 📝 to the bot’s text reply, the task runs as that person with the reply quoted in the original thread. Bot reactions are ignored. Allowlists and permissions still apply.
- **Data** — The model can send [sortable tables](https://docs.slack.dev/reference/block-kit/blocks/data-table-block/) and [bar, line, area and pie charts](https://docs.slack.dev/reference/block-kit/blocks/data-visualization-block/). An explicit block format rejection falls back to text. Markdown tables remain Markdown.

<details>
<summary>Session IDs, routing and history</summary>

- `reply_mode` selects the destination. Enabling `thread_sessions` creates separate IDs such as `C123~1712345678.123456` for a channel, `U123_C123~1712345678.123456` for a per-user channel session and `U123_D123~1712345678.123456` for a DM thread. Existing sessions remain in place.
- A parent session override or a change of profile for the thread ID keeps the parent session and skips isolation, history and aliases. Follow-ups and reaction tasks still follow the parent rules. Map both `work:GroupMessage:C123` and `work:GroupMessage:C123~*` to the same profile. Include target threads in allowlists that use full IDs. Update scheduled tasks targeting thread IDs before disabling the plugin.
- Each Slack client remembers its latest 2,048 participating channel threads in memory. Successful scheduled replies count too. Mention the bot again after a restart.
- Existing AstrBot context skips the first history lookup. Otherwise, the plugin quotes earlier text from the first page of an existing thread, up to 1,000 characters per message. A failed read leaves the current question answerable. A persistent marker per isolated session contains no message text and prevents reimport after reload, restart, reset or a new conversation.

</details>

## Troubleshooting

**Why are cards missing?** Check that the reply is streaming in a thread and the model actually called a tool. Verify both AstrBot settings in [Quick start](#quick-start). Either the plugin’s `native_task_cards` or the Slack platform’s `slack_native_task_cards` can enable cards. To disable them, turn both off.

When native cards are unavailable the plugin updates a single text checklist in place. This example was generated from simulated tool calls. The plugin currently renders these labels in Chinese.

```text
AstrBot 工具进度 · 1/2 · 1.2s
• 检索知识库 · 0.8s：已完成
• 发送表格或图表：进行中
```

Cards group consecutive successful calls to the same tool and total their durations. They omit arguments and results. Progress requests time out after three seconds. The text checklist keeps eight recent rows and summarizes earlier ones.

**Why is there only a loading indicator?** Check `agent_status` and the `agent_session_stopped` subscription. Slack shows a loading indicator without that event. The native Stop button targets the requester’s turn in the current thread.

**Why does a webhook retry receive HTTP 503?** When the event is still being processed, HTTP 503 lets Slack retry later. Failed or cancelled dispatches release the pending entry. The adapter retains up to 10,000 handled events for ten minutes.

[Changelog](CHANGELOG.md) · [Development and tests](https://github.com/wcqqq1214/astrbot_plugin_better_slack/blob/main/docs/development.md) · [AGPL-3.0](LICENSE)
