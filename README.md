<p align="center">
  <img src="logo.png" alt="Better Slack" width="96">
</p>

<h1 align="center">Better Slack</h1>

<p align="center">
  让 AstrBot 在 Slack 中线程对话、流式回复、展示工具进度，并直接发送原生表格与图表。
</p>

<p align="center">
  <a href="https://github.com/wcqqq1214/astrbot_plugin_better_slack/releases/tag/v1.1.2"><img src="https://img.shields.io/badge/version-1.1.2-4A154B?style=flat-square&logo=slack&logoColor=white" alt="Version 1.1.2"></a>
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
  <a href="#开箱即用">开箱即用</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#可选设置">可选设置</a> ·
  <a href="#常见问题">常见问题</a> ·
  <a href="#开发与许可">开发与许可</a>
</p>

---

同时支持 **Socket Mode** 与 **Webhook Mode**，需要 **AstrBot 4.30.0+**。无需改动主仓库代码，启用即刻生效，停用或卸载自动恢复 AstrBot 原始行为。

## 开箱即用

- **原生 Markdown 与安全分片**：保留标题、列表缩进、引用与 `@` 提及；超长回复在 12,000 字符内按段落与换行拆分，跨消息代码块自动闭合续接，音视频与图文按序投递。
- **自动开线程与流式输出**：在频道 `@` 机器人自动在原消息下开线程，私信则直接回复；线程内启用原生流式，频道与受限工作区平滑回退原地编辑。
- **线程任务进度卡片**：实时展示工具名称、进度、耗时并合并连续重复调用；工作区不支持原生卡片时自动降级为原地更新文本清单，绝不阻塞正答。
- **原生表格与图表**：自动解析收到的 Slack 表格，并为支持工具调用的模型提供 `slack_send_data` 工具，直接在当前会话发送可排序表格及折线图、柱状图、面积图、饼图。
- **统一去重与精确报错**：拦截 Webhook 与 Socket Mode 的重复推送（含同一消息的频道与提及事件，失败或取消即解锁重试）；将工具发图/执行失败准确标为错误，供模型与进度卡片识别。

## 快速开始

1. 在 AstrBot 的 **插件 → 已安装 → 安装插件（+）** 上传插件包，启用 **Better Slack**。
2. 在 **配置文件** 中选择 Slack 使用的配置，打开 **流式输出**；使用内置 Agent 时同步打开 **输出工具调用信息** 以展示任务进度卡片。
3. 邀请机器人进入频道，试着发送：`@AstrBot 把周一 12、周二 9、周三 18 的请求量画成柱状图`（图表需要模型支持工具调用）。

默认情况下，线程沿用原有 AstrBot 会话；在未开启免 `@` 追问时，频道线程中继续对话需再次 `@` 机器人。

<details>
<summary>还没接入 Slack？点此查看应用创建步骤</summary>

1. 打开 [Slack Apps](https://api.slack.com/apps)，选择 **Create New App → From a manifest**，选定工作区后粘贴 [默认 YAML](examples/slack-default.yaml)。
2. 在 **Basic Information → App-Level Tokens** 创建含 `connections:write` 的应用令牌；再在 **OAuth & Permissions** 安装应用并复制 `xoxb-…` Bot Token。
3. 在 AstrBot 的 **机器人** 页面新建 Slack 机器人并选择 Socket Mode，填入 `xapp-…`（`app_token`）与 `xoxb-…`（`bot_token`）。

已有 Slack 机器人可继续沿用 Socket Mode 或 Webhook，无需重新建应用。

</details>

## 可选设置

打开 **插件 → 已安装 → Better Slack → 配置**，保存后自动生效（[查看完整默认配置](examples/default.json)）。

| 想要的效果 | 插件设置 | 额外的 Slack 权限或事件 |
| --- | --- | --- |
| 只跟随已有线程回复（不在频道自动开线程） | `reply_mode=follow` | 无 |
| 每个线程拥有独立对话历史 | `thread_sessions=true` | 无 |
| 在机器人参与过的频道线程里免 `@` 追问 | `thread_followups=true` | 订阅频道 `message` 事件（见下方说明） |
| 首次进入线程时引用上下文历史 | 开启 `thread_sessions` 并设 `thread_history_limit`（1–20） | 对应会话的 `*:history` 权限 |
| 处理中加 👀、失败加 ❌ | `ack_reaction=true` | `reactions:write` |
| 展示处理状态与原生停止按钮 | `agent_status=true` | 订阅 `agent_session_stopped` 事件 |
| 给机器人回复加 📝 触发指定任务 | 在 `reaction_triggers` 添加 `memo=总结这条回复` | `reactions:read` 与 `reaction_added` |

- **频道事件订阅与命令**：公开频道免 `@` 追问或单独发送频道命令需订阅 `message.channels`（`channels:history`），私有频道需订阅 `message.groups`（`groups:history`）；新增权限后需将应用重新安装到工作区。独立线程内置 `!stop`、`!reset`、`!new`、`!stats`、`!model`（沿用 AstrBot 命令权限）。
- **会话与历史隐私**：开启 `thread_sessions` 会按线程生成独立会话 ID，若路由或白名单中填写了完整会话 ID 需同步调整；`thread_history_limit` 默认关闭，开启后首次会向模型发送线程内其他参与者的消息及作者 ID。
- **关闭任务卡片**：如需完全关闭任务进度卡片，请将插件设置 `native_task_cards` 设为 `false`，并确认 Slack 平台设置中的任务进度卡片开关也已关闭。

## 常见问题

### 免费版（Free）Slack 工作区能用吗？

可以。原生 Markdown 渲染、长消息分片、频道原地流式、事件去重与原生表格/图表均可在 Slack Free 工作区正常使用；当工作区未开放原生线程流式或原生任务卡片时，插件会自动平滑切换为原地编辑消息，不影响使用。

### 修改配置、升级或卸载插件需要重启 AstrBot 吗？

不需要。配置保存与插件重载均会即时生效；从 `1.0.0` 升级会保留已保存的开关值；卸载或停用后会自动撤回运行时 Hook 并恢复 AstrBot 原生 Slack 行为。

### 已有 Slack 机器人需要重新建应用吗？

不需要。现有 Socket Mode 或 Webhook 机器人启用插件即可获得默认能力，仅在使用免 `@` 追问、表情反馈、原生停止按钮或历史补全时才需要追加对应权限。

## 开发与许可

- 架构说明、Hook 生命周期、测试运行与发版流程：[开发文档](docs/development.md) · 版本变更记录：[CHANGELOG](CHANGELOG.md)
- 本项目基于 [AGPL-3.0](LICENSE) 协议开源。
