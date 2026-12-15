<h1 align="center">Better Slack</h1>

<p align="center">
  让 AstrBot 在 Slack 中按线程对话、流式回复、展示工具进度，直接发送表格和图表。
</p>

<p align="center">
  <a href="https://github.com/wcqqq1214/astrbot_plugin_better_slack/releases/tag/v1.1.0"><img src="https://img.shields.io/badge/version-1.1.0-4A154B?style=flat-square&logo=slack&logoColor=white" alt="Version 1.1.0"></a>
  <a href="https://github.com/wcqqq1214/astrbot_plugin_better_slack/actions/workflows/test.yml"><img src="https://img.shields.io/github/actions/workflow/status/wcqqq1214/astrbot_plugin_better_slack/test.yml?branch=main&style=flat-square&logo=githubactions&logoColor=white&label=tests" alt="Tests"></a>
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

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#两套配置">两套配置</a> ·
  <a href="#连接-slack">连接 Slack</a> ·
  <a href="#与内置适配器对比">功能对比</a> ·
  <a href="#插件设置">插件设置</a> ·
  <a href="#常见问题">常见问题</a>
</p>

Better Slack 增强 AstrBot 自带的 Slack 适配器，支持 **Socket Mode** 和 **Webhook**。需要 AstrBot 4.30.0+ 和 Python 3.12+。启用后对已运行的 Slack 实例生效，停用或卸载即可恢复内置行为。无需修改 AstrBot 核心。

## 快速开始

**已经接入 Slack** 的用户可以直接安装。第一次配置机器人，请先[连接 Slack](#连接-slack)。

1. 打开 AstrBot WebUI 的 **插件 → 已安装 → 安装插件（+）**，输入 `https://github.com/wcqqq1214/astrbot_plugin_better_slack` 或上传发布 ZIP，然后启用 Better Slack。
2. 在 **插件 → 已安装 → Better Slack → 配置** 调整开关。保存后 AstrBot 自动重载插件。若当前配置文件限制了可用插件，请将 Better Slack 加入该配置文件。
3. 想要边生成边回复，在 **配置文件** 中选择 Slack 使用的配置文件，搜索并打开 **流式输出**（`streaming_response`）。使用 AstrBot 内置 Agent 时，再打开 **输出工具调用信息**（`show_tool_use_status`）即可在流式线程中看到工具进度。AstrBot 4.30.4 默认关闭这两项。多个平台共用配置文件时，建议为 Slack 单独配置。
4. 在已邀请机器人的频道里发送「@AstrBot 把周一 12、周二 9、周三 18 的请求量画成柱状图」。默认回复在这条消息下，支持工具调用的模型可用 `slack_send_data` 发图。私信默认直接回复。

> [!IMPORTANT]
> **从旧版升级** 时，AstrBot 保留已保存的值，只补缺失项。1.0.0 默认关闭的 `native_task_cards` 会保持关闭，新补的 `reply_mode` 为 `channel`。希望继续在频道顶层回复时，选 `follow`。如果已使用开发版，原有的 13 项设置都会保留。要完整采用新版默认值，请对照[默认配置](examples/default.json)调整。

## 两套配置

| 方案 | 适合的用法 | 插件配置 | Slack App Manifest |
| --- | --- | --- | --- |
| **A · 默认** | 共享频道。@ 机器人后在线程中回复，继续使用原有 AstrBot 会话。 | [default.json](examples/default.json) | [slack-default.yaml](examples/slack-default.yaml) |
| **B · 个人 Agent** | 每个线程独立对话，可以直接追问、引用已有讨论、查看处理状态并停止任务。 | [agent.json](examples/agent.json) | [slack-agent.yaml](examples/slack-agent.yaml) |

**从 A 切到 B**，打开 `thread_sessions`、`thread_followups`、`ack_reaction`、`agent_status`，将 `thread_history_limit` 设为 `10`，并补齐下方的 Slack 权限和事件。两套方案均不预设表情任务。

B 会接收机器人所在频道的普通消息。首次加入已有讨论时，最多会将 10 条历史消息的作者 ID 和文字发给模型，可能包含其他人的发言。只想隔离上下文时，单独开启 `thread_sessions` 即可，历史条数保持 `0`。

JSON 文件列出了全部 13 项插件设置，可在面板中对照填写。手动部署时，将所需字段合并到 `data/config/astrbot_plugin_better_slack_config.json` 后重载插件。YAML 文件用于 Slack App，令牌只填在 AstrBot 的 Slack 机器人设置中。

## 连接 Slack

### 新建应用

1. 打开 [Slack Apps](https://api.slack.com/apps)，选择 **Create New App → From a manifest**，选择工作区，切换到 YAML，粘贴上表中一份 [Manifest](https://docs.slack.dev/reference/app-manifest/) 的完整内容并创建。两份模板都使用 [Socket Mode](https://docs.slack.dev/apis/events-api/using-socket-mode/)。
2. 在 **Basic Information → App-Level Tokens** 创建带 [`connections:write`](https://docs.slack.dev/reference/scopes/connections.write/) 的应用级令牌（`xapp-…`）。在 **OAuth & Permissions** 安装到工作区，复制 **Bot User OAuth Token**（`xoxb-…`）。
3. 在 AstrBot 的 **机器人** 页面添加 Slack，连接模式选 `socket`。`bot_token` 填 `xoxb-…`，`app_token` 填 `xapp-…`。保存并启用，邀请机器人加入目标频道。
4. 如果使用 B，请在插件配置中同步开启对应功能。Slack 授权与插件开关各自独立。

**使用 Webhook** 时，关闭 Slack App 的 Socket Mode。AstrBot 连接模式选 `webhook`，填写 `bot_token` 和 `signing_secret`。将 **Event Subscriptions** 与 **Interactivity & Shortcuts** 的 Request URL 指向同一公网 HTTPS 回调地址。统一 Webhook 模式使用 AstrBot 提供的 URL，独立部署的默认路径为 `/astrbot-slack-webhook/callback`。

### 已有应用

保留现有 Manifest，按功能合并 **OAuth & Permissions → Bot Token Scopes** 和 **Event Subscriptions → Subscribe to bot events**。新增权限后将应用重新安装到工作区。

| 功能 | Bot Token Scopes | Bot Events |
| --- | --- | --- |
| A · 频道提及和发消息 | `app_mentions:read`、`chat:write`、`channels:read`、`groups:read`、`users:read` | `app_mention` |
| A · 私信和文件 | `im:read`、`im:history`、`im:write`、`files:read`、`files:write` | `message.im` |
| B · 公开频道追问和快捷命令 | `channels:history` | [`message.channels`](https://docs.slack.dev/reference/events/message.channels/) |
| B · 私有频道追问和快捷命令 | `groups:history` | [`message.groups`](https://docs.slack.dev/reference/events/message.groups/) |
| B · 👀 和 ❌ 反馈 | [`reactions:write`](https://docs.slack.dev/reference/methods/reactions.add/) | 无需新增 |
| B · 原生状态和停止 | [`chat:write`](https://docs.slack.dev/reference/methods/agents.sessions.setStatus/) | [`agent_session_stopped`](https://docs.slack.dev/reference/events/agent_session_stopped/) |
| 另选 · 表情触发任务 | [`reactions:read`](https://docs.slack.dev/reference/methods/reactions.get/) 和 `users:read` | [`reaction_added`](https://docs.slack.dev/reference/events/reaction_added/) |

[历史补全](https://docs.slack.dev/reference/methods/conversations.replies/)使用对应会话的 `*:history` 权限，无需新增事件。可按实际使用的频道类型缩小授权范围。仅订阅 `app_mention` 时，Slack 不会推送普通频道追问或单独发送的 `!stats`。

## 与内置适配器对比

对照 [AstrBot 4.30.4 的 Slack 适配器](https://github.com/AstrBotDevs/AstrBot/tree/v4.30.4/astrbot/core/platform/sources/slack) 和[工具输出逻辑](https://github.com/AstrBotDevs/AstrBot/blob/v4.30.4/astrbot/core/agent_output.py)。两者都支持 Socket Mode、Webhook、图片、文件、语音和按钮。其他版本的内置功能可能不同。

| 场景 | AstrBot 4.30.4 | Better Slack |
| --- | --- | --- |
| 排版与长代码 | 使用 Slack `mrkdwn` 文本块。 | 使用原生 Markdown，按段落和换行拆分，每片最多 12,000 字符，跨片续接代码围栏。 |
| 回复位置 | 发送到会话，普通回复不带线程时间戳。 | 跟随已有线程，可自动开线程。工具直发和附件沿用当前回复位置。 |
| 会话与唤醒 | 由 AstrBot 的平台、用户隔离和唤醒规则决定。 | 可按线程隔离，支持免 @ 追问、历史补全和 `!` 命令。 |
| 流式输出 | 根据策略整段或分段发送。 | 线程优先走原生流，顶层回复或原生流不可用时原地更新。 |
| 工具进度 | 可显示工具名和结果摘要。 | 在线程中显示任务卡片，包含进度、耗时和失败状态。 |
| 表格与图表 | 通过普通消息展示结果。 | 读取表格，为当前 Slack 请求提供可排序表格和四类图表工具。 |
| 处理反馈 | 使用 AstrBot 的常规消息与命令。 | 可开启表情反馈、原生处理状态、停止按钮和表情任务。 |
| 重复投递 | 没有跨提及与频道消息的统一去重。 | 按事件 ID 去重，同一条消息的 `app_mention` 和 `message` 只处理一次。 |
| 工具失败 | 部分失败以普通文本返回。 | 标记直接发图、发送消息和常用内置工具的失败，供模型及进度卡片识别。 |

## 插件设置

| 键名 | 新安装默认值 | 使用说明 |
| --- | --- | --- |
| `enable_progressive_streaming` | `true` | 启用原生 Markdown、长消息分片和渐进式回复。流式输出另受 AstrBot 配置控制。 |
| `native_task_cards` | `true` | 在线程流式回复中显示工具进度。原生卡片不可用时显示文本清单。 |
| `enable_event_dedup` | `true` | 对 Socket Mode 和 Webhook 的重复事件去重。 |
| `enable_structured_tool_errors` | `true` | 为 Slack 请求标记工具错误。 |
| `reply_mode` | `channel` | `channel` 在频道自动开线程，`follow` 仅跟随已有线程，`always` 在频道和私信都开线程。 |
| `thread_sessions` | `false` | 按线程隔离对话和任务，保留平台按用户隔离的规则。 |
| `thread_followups` | `false` | 在机器人发起或已经成功回复的频道线程里免 @ 追问。 |
| `thread_commands` | `true` | 只在开启 `thread_sessions` 的独立线程内识别快捷命令。 |
| `thread_history_limit` | `0` | 独立线程首次引用的历史条数，取值 0–20。0 关闭。 |
| `ack_reaction` | `false` | 开始处理时加 👀，首次回复或结束时移除，失败时加 ❌。 |
| `agent_status` | `false` | 在线程中显示原生处理状态。订阅停止事件后，发起人可停止自己的任务。 |
| `native_data_blocks` | `true` | 将收到的 Slack 表格转成文本，并提供 `slack_send_data` 工具。 |
| `reaction_triggers` | `[]` | 每行一个 `表情名=任务`，留空时不触发。 |

### 在线程里工作

使用方案 B，在频道里发「@AstrBot 帮我分析这段日志」，收到回复后在同一线程追问「给出修复步骤」。普通的 `stop` 会作为聊天内容，`!stop` 才是快捷命令。显式唤醒前缀和 @ 仍由 AstrBot 处理。只提及其他用户时，机器人不会自动加入。

- **快捷命令**　`!stats` 查看用量，`!stop` 停止当前会话任务，`!reset` 清空上下文，`!new` 新建对话，`!model 2` 对应 `provider 2`。沿用内置命令权限，共享群聊的重置和新建仍需管理员权限。
- **表情任务**　在 `reaction_triggers` 添加 `memo=请把这条回复整理成三项待办`。用户给机器人自己的文字回复加 📝 后，插件以该用户的身份将任务和引用送回原线程，忽略机器人操作。白名单与权限规则继续生效。
- **数据展示**　模型可发送[可排序表格](https://docs.slack.dev/reference/block-kit/blocks/data-table-block/)和[柱状图、折线图、面积图或饼图](https://docs.slack.dev/reference/block-kit/blocks/data-visualization-block/)。Slack 明确拒绝数据块格式时改发文字。普通 Markdown 表格不会自动转图。

<details>
<summary>会话 ID、配置路由与历史记录</summary>

- `reply_mode` 控制回复位置。开启 `thread_sessions` 才会生成新会话 ID。频道示例为 `C123~1712345678.123456`，按用户隔离的频道为 `U123_C123~1712345678.123456`，私信线程为 `U123_D123~1712345678.123456`。原会话不会被迁移或删除。
- 原会话有专属覆盖设置或线程 ID 会切换配置文件时，插件保留原会话并跳过隔离、历史补全与快捷命令。免 @ 追问和表情任务继续使用原会话规则。配置映射可同时覆盖 `work:GroupMessage:C123` 和 `work:GroupMessage:C123~*`。按完整 ID 匹配的白名单也要包含目标线程。停用前请调整指向线程 ID 的定时任务。
- 每个 Slack 客户端在内存中记录最近 2,048 个已参与的频道线程。定时任务成功发送到线程也算参与。重启后可再次 @ 机器人。
- 首次请求已有 AstrBot 上下文时会跳过历史补全。否则只引用已有线程首个返回页中早于当前请求的文字，每条最多 1,000 字符。读取失败仍会回答。插件为独立会话持久保存一个不含正文的标记，重载、重启、重置或新建对话后不会再次导入旧消息。

</details>

## 常见问题

**开了卡片，为什么没看到？** 确认当前回复在线程中、模型实际调用了工具，并检查[快速开始](#快速开始)的两个 AstrBot 开关。插件的 `native_task_cards` 和 Slack 平台的 `slack_native_task_cards` 任一开启即可。彻底关闭时请同时关掉两处。

原生卡片不可用时，插件会原地更新一条文本清单。下面是用模拟工具调用生成的回退示例。

```text
AstrBot 工具进度 · 1/2 · 1.2s
• 检索知识库 · 0.8s：已完成
• 发送表格或图表：进行中
```

连续成功调用相同工具时，卡片合并次数与耗时，工具参数和结果不写进卡片。单次进度请求的超时为 3 秒，文本清单保留最近 8 项并汇总更早的进度。

**为什么只有处理指示器？** 检查 `agent_status` 和 `agent_session_stopped` 订阅。未订阅时 Slack 只显示加载状态。原生停止按钮只停止发起人在当前线程的请求。

**Webhook 重试时为什么返回 503？** 同一事件仍在处理时，插件用 503 让 Slack 稍后重试。入队失败或取消会释放占位。已处理事件最多保留 10,000 条，10 分钟后过期。

[更新日志](CHANGELOG.md) · [开发与测试](https://github.com/wcqqq1214/astrbot_plugin_better_slack/blob/main/docs/development.md) · [AGPL-3.0](LICENSE)
