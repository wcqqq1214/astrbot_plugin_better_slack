# Changelog

## [Unreleased]

### 新增

- 可选自动开线程、独立线程会话、免 @ 追问、内置命令别名和首次进入时的历史引用。
- 支持 👀 和 ❌ 反馈、Slack 原生处理状态与停止按钮，以及配置表情触发的任务。
- 支持读取 Slack 表格，并由当前 Slack 对话专用的工具发送可排序表格和四类图表。
- 任务卡片展示工具名称、进度与耗时，合并连续重复调用。频道消息和提及事件可按同一条原消息去重。

### Added

- Optional automatic threads, isolated conversations, follow-ups without a mention, command aliases and first-entry history.
- Reaction feedback, native processing status and Stop, and configurable reaction tasks.
- Slack table input and a request-scoped tool for sortable tables and four chart types.
- Progress counts, timing and grouped tool calls on task cards. Deduplication across message and mention events for the same post.

### 修复

- 免 @ 追问和表情任务不再误触内置命令。频道使用单独配置时，仍可在原会话中追问和触发表情任务。
- 线程历史只补充一次，重置或新建对话后不会因重启重新导入。定时消息成功发送到线程后也可直接追问。
- 读取以 `Error:` 开头的普通日志时，文件工具不再把正文误报为执行失败。

### Fixed

- Kept automatic follow-ups and reaction tasks separate from command matching and available under custom channel profiles.
- Preserved one-time thread history across reloads, resets and new conversations. Successful scheduled thread replies now allow follow-ups.
- Stopped treating ordinary log text beginning with `Error:` as a file read failure.

## [v1.0.0] - 2026-12-15

### 新增

- **Slack 原生 Markdown 渲染与智能分片**：支持使用 Slack `markdown_text` 与 `markdown` block 发送回复，完整保留嵌套列表、引用与用户提及；超长回复按段落与换行边界拆分为 ≤ 12,000 字符分片，跨分片代码块自动闭合续接，仅对 `no_text` 拒收片段回退纯文本。
- **渐进式流式回复**：在已有线程中启用原生流式接口（`chat.startStream` / `chat.appendStream` / `chat.stopStream`），频道顶层消息与受限工作区自动切换为原地编辑；工具发送媒体或直接消息前自动封口文本流并保持原线程上下文。
- **可选任务进度卡片（`native_task_cards`）**：在线程流式回复中实时展示工具执行状态（`plan` 任务卡片），支持 3 秒独立超时保护、限流合并、过期续期与原地文本进度降级；进度异常绝不阻塞或吞掉最终回答。
- **统一事件去重（`enable_event_dedup`）**：拦截 Webhook 与 Socket Mode 重复 `event_id` 投递，处理中重试返回 HTTP `503` 保留安全重试语义，失败或取消立即解锁。
- **结构化工具报错与热绑定生命周期（`enable_structured_tool_errors`）**：将直接消息投递失败及常用内置工具报错转为结构化 `isError=True` 结果，兼容自带核心修复的 AstrBot 版本，支持热安装重绑与卸载恢复。

### Added

- **Native Slack Markdown & fence-safe splitting**: Render replies with Slack `markdown_text` and `markdown` blocks, preserving nested lists, quotes, and mentions; split long answers under 12,000 characters while keeping code fences balanced across chunks, falling back to plain text only for `no_text` rejections.
- **Progressive streaming**: Stream threaded replies natively via `chat.startStream` / `chat.appendStream` / `chat.stopStream`, falling back smoothly to in-place edits for top-level channel messages and fallback workspaces; seal active text streams and retain thread context before direct tool sends and media.
- **Opt-in task progress cards (`native_task_cards`)**: Display live tool progress (`plan` cards) in threaded replies with isolated 3s timeouts, rate-limit coalescing, single-shot card renewal, and compact text fallback; progress failures never suppress final answers.
- **Event deduplication (`enable_event_dedup`)**: Deduplicate `event_id` across Webhook and Socket Mode deliveries, returning `503` while in flight and releasing failed or cancelled deliveries for safe retries.
- **Structured tool errors & hot-rebind lifecycle (`enable_structured_tool_errors`)**: Surface direct-delivery and built-in tool failures as structured `isError=True` results idempotently alongside core fixes, with generation-guarded hot-binding and clean restore on plugin unload.
