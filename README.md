<h1 align="center">Better Slack</h1>

<p align="center">
  让 AstrBot 在 Slack 线程中流式回复，展示工具进度，发送原生表格和图表。
</p>

<p align="center">
  <a href="https://github.com/wcqqq1214/astrbot_plugin_better_slack/releases/tag/v1.1.0"><img src="https://img.shields.io/badge/version-1.1.0-4A154B?style=flat-square&logo=slack&logoColor=white" alt="Version 1.1.0"></a>
  <a href="https://github.com/AstrBotDevs/AstrBot"><img src="https://img.shields.io/badge/AstrBot-%E2%89%A54.30.0-0EA5E9?style=flat-square" alt="AstrBot ≥ 4.30.0"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-%E2%89%A53.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python ≥ 3.12"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-64748B?style=flat-square" alt="License: AGPL-3.0"></a>
</p>

<p align="center">
  <img src="https://count.getloli.com/get/@astrbot_plugin_better_slack?theme=moebooru" alt="仓库访问计数">
</p>

<p align="center">
  <strong>简体中文</strong> · <a href="README_en.md">English</a>
</p>

## 快速开始

1. 在 AstrBot 的 **插件 → 已安装 → 安装插件（+）** 上传插件 ZIP，启用 Better Slack。
2. 在 **配置文件** 中选择 Slack 使用的配置，打开 **流式输出**。使用内置 Agent 时，同时打开 **输出工具调用信息** 即可显示任务进度。
3. 邀请机器人加入频道，试试「@AstrBot 把周一 12、周二 9、周三 18 的请求量画成柱状图」。绘图需要模型支持工具调用。

默认在频道中 @ 机器人后，它会在消息下开线程，私信则直接回复。线程沿用原有会话，追问时仍需 @ 机器人。

<details>
<summary>还没接入 Slack？</summary>

1. 打开 [Slack Apps](https://api.slack.com/apps)，选择 **Create New App → From a manifest**，选定工作区后粘贴 [默认 YAML](examples/slack-default.yaml)。
2. 在 **Basic Information → App-Level Tokens** 创建带 `connections:write` 的应用令牌。在 **OAuth & Permissions** 安装应用并复制 Bot User OAuth Token。
3. 在 AstrBot 的 **机器人** 页面创建 Slack 机器人，选择 Socket Mode，将 `xapp-…` 填入 `app_token`，`xoxb-…` 填入 `bot_token`。

已有 Slack 机器人可继续使用 Socket Mode 或 Webhook，无需重新创建应用。

</details>

## 可选设置

打开 **插件 → 已安装 → Better Slack → 配置**，保存后自动生效。[查看全部默认值](examples/default.json)

| 想要的效果 | 插件设置 | 额外的 Slack 权限或事件 |
| --- | --- | --- |
| 只跟随已有线程 | `reply_mode=follow` | 无 |
| 每个线程独立对话 | `thread_sessions=true` | 无 |
| 在机器人参与的线程里免 @ 追问 | `thread_followups=true` | 频道消息订阅，见下方 |
| 首次加入线程时引用历史 | 开启线程隔离并设置 `thread_history_limit`（1–20） | 对应会话的 `*:history` 权限 |
| 处理中加 👀，失败时加 ❌ | `ack_reaction=true` | `reactions:write` |
| 显示处理状态和停止按钮 | `agent_status=true` | 订阅 `agent_session_stopped` |
| 给机器人回复加 📝 触发总结 | 在 `reaction_triggers` 添加 `memo=总结这条回复` | `reactions:read` 和 `reaction_added` |

独立线程默认支持 `!stop`、`!reset`、`!new`、`!stats` 和 `!model`，沿用 AstrBot 命令权限。免 @ 追问和单独发送的频道命令需要订阅公开频道的 `message.channels`（`channels:history`）或私有频道的 `message.groups`（`groups:history`）。新增权限后请将应用重新安装到工作区。

历史补全默认关闭。开启后，其他参与者的发言和作者 ID 可能会发送给模型。
