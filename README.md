<h1 align="center">Better Slack</h1>

<p align="center">
  在不修改主仓库核心代码的前提下，全面升级 AstrBot 的 Slack 体验：原生 Markdown 渲染、渐进式流式回复、可选任务进度卡片、事件去重与结构化报错。
</p>

<p align="center">
  <a href="https://github.com/wcqqq1214/astrbot_plugin_better_slack/releases/tag/v1.0.0"><img src="https://img.shields.io/badge/version-1.0.0-4A154B?style=flat-square&logo=slack&logoColor=white" alt="Version 1.0.0"></a>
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
  <a href="#效果对比">效果对比</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="#原生-markdown-与渐进式流式">Markdown 与流式</a> ·
  <a href="#任务进度卡片">任务进度卡片</a> ·
  <a href="#事件去重与工具报错">去重与报错</a> ·
  <a href="#插件设置">插件设置</a> ·
  <a href="#安全兼容性与说明">安全与说明</a>
</p>

---

Better Slack 是专为 **AstrBot ≥ 4.30.0** 打造的 Slack 运行时增强外挂，同时支持 **Socket Mode** 与 **Webhook Mode**。启用后自动热绑定正在运行的 Slack 适配器并同步更新新建实例；停用或卸载后自动撤回所有 Hook，完整恢复 AstrBot 原始行为。

## 效果对比

| 能力维度 | AstrBot 原生 Slack 适配器 | Better Slack |
| --- | --- | --- |
| **Markdown 渲染** | 仅 `section.mrkdwn`，嵌套列表与标准 Markdown 易失真 | 原生 `markdown_text` / `markdown` block，保留列表缩进、引用与 `<@U...>` 提及 |
| **超长回复与代码块** | 单块超 3,000 字符易触发 `invalid_blocks` 或截断报错 | 按段落/换行智能拆分为 ≤ 12,000 字符分片，跨分片代码块自动闭合与续接 |
| **流式输出体验** | 不支持流式（`support_streaming_message=False`），整段完成后才发送 | 线程内使用 `chat.startStream` 等原生流式接口；频道顶层与受限工作区平滑回退 `chat.update` 原地编辑 |
| **工具进度可见性** | 无工具执行反馈 | 可选 `native_task_cards` 展示实时 `plan` 任务进度卡片（支持降级为文本清单），任何异常均不阻塞正答 |
| **事件重推去重** | Slack 3s 超时重推或并发投递会重复回复 | Webhook & Socket Mode 统一 `event_id` 去重（处理中返回 `503` 保留重试，失败/取消立即解锁） |
| **工具失败感知** | 直接发图失败或计算机工具报错常返回普通字符串，模型误以为成功 | 结构化转换为 `CallToolResult(isError=True)`，模型与任务卡片均准确感知失败 |

## 快速开始

### 1. 安装与生效

1. 在 AstrBot 管理面板 **插件 → 安装插件** 中导入本仓库，或克隆/放置到 `data/plugins/astrbot_plugin_better_slack`。
2. 启用插件即可，**无需修改 AstrBot 主代码、无需重启容器或进程**——已启动的 Slack 适配器会自动热绑定。
3. 如需开启渐进式流式输出，请在 AstrBot **配置 → 对话设置** 中确认已打开 **流式输出（`streaming_response`）**。

### 2. 开启任务进度卡片（可选）

任务进度卡片默认关闭，可在以下任一位置启用（仅在已有 `thread_ts` 的线程回复中展示）：

- **插件设置（推荐）**：打开 **启用 Slack 任务进度卡片（`native_task_cards`）**，保存并重载插件；或
- **平台配置**：在 Slack 平台设置中勾选 **Slack 任务进度卡片（`slack_native_task_cards`）**。

> [!NOTE]
> 当工作区支持 Slack 流式卡片接口时展示原生 `plan` 进度卡片；若当前工作区权限受限或拒绝卡片请求，会自动平滑降级为一条原地 `chat.update` 的文本进度清单，始终不耽误正文发送。

<details>
<summary>查看 Slack App 权限与工作区兼容说明</summary>

| 能力范围 | 所需 Slack 权限 / 条件 | 说明 |
| --- | --- | --- |
| 原生 Markdown、分片、频道原地流式、去重 | 标准机器人权限（`chat:write` 等） | **Slack Free 免费工作区即可开箱即用**，不要求付费套餐 |
| 线程原生流式（`chat.startStream`） | Slack Agents & AI Apps + `chat:write` + 已有 `thread_ts` | 不支持时自动按 `AsyncWebClient` 缓存降级为 `chat.update` 原地编辑，不反复试错 |
| 原生 `plan` 任务进度卡片 | 工作区支持 `task_display_mode="plan"` + 已有 `thread_ts` | 被工作区拒绝时自动切换为紧凑型文本进度消息 |

</details>

## 原生 Markdown 与渐进式流式

- **完整保留排版语义**：通过 `markdown_text` 与 `markdown` block 渲染标题、引用、嵌套列表、行内代码与 `<@U...>` 用户提及。
- **围栏感知分片**：超出 12,000 字符上限的文本或代码输出会在段落与换行处拆分；跨消息切开的代码块会自动补全结尾围栏并在下一分片重新开启，完整保留原始缩进。
- **精准兼容性兜底**：若 Slack 返回 `no_text` 拒绝特定分片（例如孤立 `#` 等空白渲染结果），仅对被拒片段回退为 `mrkdwn=False` 纯文本；对网络超时或未知发送状态**绝不盲目重发**，防止重复刷屏。
- **流式协同与工具顺序保证**：
  - 生成停顿时按 `1.5s` 节流刷新；
  - 当工具调用 `send_message_to_user` 或输出图片/附件时，先加锁封口当前文本流并继承当前线程上下文（`thread_ts`），再发送媒体并开启后续段落，确保图文与工具结果顺序严谨、线程不迷路。

## 任务进度卡片

- **实时 `plan` 状态更新**：在线程流式回复中动态展示 `AstrBot 工具进度` 卡片，逐一跟踪每个工具的 `in_progress` → `complete` / `error` 状态（并自动过滤自身产生的进度事件，不污染对话追踪摘要）。
- **正文优先、故障隔离**：
  - 每次进度请求拥有独立的 **3 秒超时**，并禁用 SDK 自动重试；出现限流、网络超时或接口拒收时合并/跳过后续更新，日志中仅输出脱敏状态，**绝不阻塞工具执行或吞掉最终回答**；
  - 若流式状态过期（`message_not_in_streaming_state`）会自动续期一次；生成中途取消或异常结束时，未确认任务会被封口为失败（`（状态未确认）`）；
  - 当降级为原地文本清单且工具调用超过 8 项时，自动折叠早期完成计数，保持界面清爽。

## 事件去重与工具报错

- **Webhook & Socket Mode 统一去重**：对 Slack `event_id` 维护并发在途集与已完成缓存（最多 10,000 条、10 分钟过期）。
  - 同一事件仍在转换/入队中时，Webhook 返回 HTTP `503` 让 Slack 安全重推，避免并发双响应；
  - 若消息转换、入队失败或任务被取消，会立即释放并发占位，确保后续重试不被误丢。
- **结构化工具报错（`isError=True`）**：统一覆盖直接发消息工具（`tool_direct_result`）投递失败、`send_message_to_user` 失败以及内置计算机工具（Shell / Python / 文件读写）报错，避免核心运行时误填充“成功/已发送”占位语，同时让 LLM 与任务卡片准确识别失败并停止错误推理。

## 插件设置

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `enable_progressive_streaming` | `true` | 开启 Slack 原生 Markdown 渲染、12,000 字分片与渐进式流式回复。 |
| `native_task_cards` | `false` | 开启线程回复内的可选任务进度卡片（不支持时自动降级文本进度）。 |
| `enable_event_dedup` | `true` | 统一启用 Slack Webhook 与 Socket Mode 的 `event_id` 去重。 |
| `enable_structured_tool_errors` | `true` | 将直接发送失败及常见内置工具报错转换为结构化 `CallToolResult(isError=True)`。 |

> 修改上述任意开关后，在 AstrBot 插件管理页重载插件即可生效。

## 常见问题

### 热安装、修改配置或卸载后需要重启 AstrBot 吗？

不需要。插件启动时会自动热绑定已运行的 `SlackAdapter` 实例，并在停用/卸载时安全撤回所有 Hook、恢复原有 `support_streaming_message` 能力标记与事件处理器。

### 为什么群频道顶层回复没有使用 `chat.startStream`？

Slack 官方 `chat.startStream` 接口强制要求在已有线程（`thread_ts`）中调用。因此 Better Slack 在线程回复中使用原生流式，在频道顶层回复中使用 `chat.postMessage` + `chat.update` 原地 Markdown 编辑，两端视觉上同样连贯。

### 可以和包含核心 Bug 修复的 AstrBot 分支/补丁共存吗？

可以。插件内的结构化报错 Hook（例如直接发送失败上报、`present_turn` 清理与 `tool_loop_agent_runner` 协调）均做了幂等检测，当底层 AstrBot 已经合入或携带对应修复时不会重复注入报错块。

## 安全、兼容性与说明

- **代数保护与干净卸载**：所有运行时 Hook 均带有独立 generation 标识；插件重载或卸载只会停用自身代数，不粗暴覆盖其他外挂可能包装的同点位 Hook。
- **异步生成器安全关闭**：在分发 `present_turn`、`InternalAgentSubStage.process` 及工具流时均通过 `async with aclosing(...)` 管理生命周期，避免流式发送报错或用户中止时残留下游生成器与回合锁。
- **日志脱敏**：进度卡片与流式恢复异常仅记录错误原因，不打印用户对话正文或敏感 Token。
- **开发与自检**：
  - 代码规范与类型检查：`uv run ruff check . && uv run mypy`
  - 对照未改动的 AstrBot 源码运行测试：`PYTHONPATH=/path/to/AstrBot pytest tests/`

本项目基于 [AGPL-3.0](LICENSE) 协议开源。
