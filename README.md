<h1 align="center">Slack 增强（流式回复与任务卡片）</h1>

<p align="center">
  为 AstrBot 的 Slack 适配器提供原生 Markdown 渲染、渐进式流式回复、可选任务进度卡片与事件去重，无需修改主仓库代码。
</p>

<p align="center">
  <a href="https://github.com/wcqqq1214/astrbot_plugin_slack_enhanced/releases/tag/v1.0.0"><img src="https://img.shields.io/badge/version-1.0.0-4A154B?style=flat-square&logo=slack&logoColor=white" alt="Version 1.0.0"></a>
  <a href="https://github.com/wcqqq1214/astrbot_plugin_slack_enhanced/actions/workflows/test.yml"><img src="https://img.shields.io/github/actions/workflow/status/wcqqq1214/astrbot_plugin_slack_enhanced/test.yml?branch=main&style=flat-square&logo=githubactions&logoColor=white&label=tests" alt="Tests"></a>
  <a href="https://github.com/AstrBotDevs/AstrBot"><img src="https://img.shields.io/badge/AstrBot-%E2%89%A54.30.0-0EA5E9?style=flat-square" alt="AstrBot ≥ 4.30.0"></a>
  <a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-%E2%89%A53.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python ≥ 3.12"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-AGPL--3.0-64748B?style=flat-square" alt="License: AGPL-3.0"></a>
</p>

<p align="center">
  <img src="https://count.getloli.com/get/@astrbot_plugin_slack_enhanced?theme=moebooru" alt="仓库访问计数">
</p>

<p align="center">
  <strong>简体中文</strong> · <a href="README_en.md">English</a>
</p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#原生-markdown-与流式回复">Markdown 与流式</a> ·
  <a href="#任务进度卡片">任务进度卡片</a> ·
  <a href="#事件去重与工具报错">去重与报错</a> ·
  <a href="#插件设置">插件设置</a> ·
  <a href="#常见问题">常见问题</a>
</p>

---

以外挂插件形式增强 AstrBot 内置 Slack 适配器（支持 Socket Mode 与 Webhook Mode）。启用后自动为已运行及新建的 Slack 实例注入增强能力，禁用或卸载插件后自动恢复 AstrBot 原始行为。需要 **AstrBot 4.30.0+**。

## 快速开始

### 安装与生效

1. 在 AstrBot 管理面板 **插件 → 安装插件** 中导入本仓库，或将项目放入 `data/plugins/astrbot_plugin_slack_enhanced`。
2. 启用插件后无需修改主仓库代码，已运行的 Slack 平台实例会自动热绑定。
3. 如需体验原生流式回复，请确保在 AstrBot **配置 → 对话设置** 中开启 **流式输出（streaming_response）**。

### 开启任务进度卡片（可选）

任务进度卡片默认关闭，可在以下任一位置开启（仅在已有 `thread_ts` 的线程回复中生效）：

- 在 **插件设置** 中开启 **启用 Slack 任务进度卡片（`native_task_cards`）** 并重载插件；或
- 在 Slack 平台配置中开启 `slack_native_task_cards`。

> [!NOTE]
> 在支持 Slack Agents & AI Apps（`chat:write` + 线程流式权限）的线程中，会直接渲染原生 `plan` 任务卡片；不支持原生卡片的工作区会自动降级为一条原地更新的文本进度消息。

## 原生 Markdown 与流式回复

- **原生 Markdown 渲染**：使用 Slack `markdown_text` / `markdown` block 发送回复，完整保留嵌套无序/有序列表、行内代码、链接与 `<@U...>` 用户提及，不再因 `mrkdwn` 转换丢失列表缩进与边界。
- **12,000 字符智能分片**：长文本与代码回复按段落与换行边界拆分为多个 ≤ 12,000 字符的块；跨消息拆分的围栏代码块（` ``` ` / ` ~~~ `）会自动闭合并在下一条重新打开，且不丢弃源代码缩进。
- **混合图文与兼容兜底**：图片消息会尽量与相邻 Markdown 文本按原始顺序合并发送；遇到 Slack `no_text` 拒收（如未闭合 `#` 等空渲染 Markdown）时，仅对被拒片段回退为纯文本（`mrkdwn=False`），绝不因网络超时或未知结果重复重发。
- **线程原生流式 + 频道流式编辑**：
  - 在已有线程中优先使用 `chat.startStream` / `chat.appendStream` / `chat.stopStream`；若工作区未开启流式权限，自动缓存并回退为 `chat.postMessage` / `chat.update` 原地编辑。
  - 生成中发生暂停（如等待工具执行）时按 1.5s 节流刷新；调用工具直接发消息或发送图片前会自动封口当前文本流并保持原线程上下文，确保输出顺序不乱。

## 任务进度卡片

- **原生 `plan` 卡片**：在线程流式回复期间实时展示 `AstrBot 工具进度`，每个工具调用对应独立 `task_update` 状态（`in_progress` → `complete` / `error`）。
- **容错与不阻塞正答**：
  - 每次进度请求均带 3 秒独立超时，不开启 SDK 自动重试；进度请求失败、限流或超时时记录脱敏日志并跳过/合并更新，绝不阻塞工具执行或吞掉最终回答。
  - 超过流式有效期（`message_not_in_streaming_state`）时自动续期一次；生成被中断或取消时会将未确认任务标记为失败（`（状态未确认）`）。
- **文本进度降级**：当工作区拒绝 `task_display_mode="plan"` 时自动切换为一条原地 `chat.update` 的文本进度清单；超过 8 项工具调用时自动折叠早期状态计数，保持消息紧凑。

## 事件去重与工具报错

- **Webhook 与 Socket Mode 统一去重**：对 Slack `event_id` 进行并发占位与已完成去重（最多保留 10,000 条、10 分钟 TTL）。
  - 同一事件仍在处理中时，Webhook 返回 `503` 让 Slack 保留安全重试；
  - 转换或入队失败（含取消）会立即释放占位，保证后续重试可正常处理，不会丢失消息。
- **结构化工具报错**：将直接发送工具（`tool_direct_result`）失败、`send_message_to_user` 及常用内置计算机工具（Shell / Python / 文件读写）的执行失败转为 `CallToolResult(isError=True)`，让模型与任务进度卡片都能准确识别工具失败状态。

## 插件设置

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `enable_progressive_streaming` | `true` | 启用 Slack 原生 Markdown 渲染与渐进式流式回复。 |
| `native_task_cards` | `false` | 在 Slack 线程回复中启用原生任务进度卡片（支持降级为文本进度）。 |
| `enable_event_dedup` | `true` | 启用 Slack Webhook 与 Socket Mode 事件去重。 |
| `enable_structured_tool_errors` | `true` | 将直接发送失败及常用内置工具失败转为结构化 `isError=True` 结果。 |

> 修改配置后请重载插件使配置生效。

## 常见问题

### 热安装或重载后需要重启 AstrBot 吗？

不需要。插件在加载和初始化时会自动重绑已启动的 Slack 适配器，并在卸载/停用时自动撤回运行期 Hook，恢复 AstrBot 原始行为。

### 为什么频道顶层消息没有使用 `chat.startStream`？

Slack 官方原生流式接口（`chat.startStream`）要求在已有线程（`thread_ts`）中发起；因此线程内回复使用原生流式，而频道顶层消息自动使用 `chat.postMessage` + `chat.update` 原地 Markdown 编辑，呈现一致的渐进式输出体验。

### 为什么开了 `native_task_cards` 却看到文本版进度？

若机器人缺少 Slack 流式卡片权限或当前工作区未启用相关特性，Slack 会拒绝 `task_display_mode="plan"`，插件会自动平滑降级为一条原地更新的文本进度消息，不会影响正常回答。

## 开发与许可证

- 代码检查与单元测试：`uv run ruff check . && uv run mypy`
- 联合宿主环境回归测试：`PYTHONPATH=/path/to/AstrBot pytest tests/`

本项目采用 [AGPL-3.0](LICENSE) 许可证。
