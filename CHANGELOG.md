# Changelog

## [Unreleased]

## [v1.1.0] - 2026-12-15

### 升级说明

- 新安装默认在频道开线程（`reply_mode=channel`），私信直接回复。任务卡片、表格与图表、独立线程快捷命令默认开启。线程隔离、免 @ 追问和历史补全仍需主动开启。
- 已保存的值保持不变。使用 1.0.0 默认配置的用户需手动开启 `native_task_cards`。希望继续在频道顶层回复时，将 `reply_mode` 设为 `follow`。
- 在插件卡片的「配置」中调整开关。任务卡片还需要在 Slack 使用的 AstrBot 配置文件中开启「流式输出」和「输出工具调用信息」。

### Upgrade notes

- Fresh installs start threads in channels (`reply_mode=channel`) and reply directly in DMs. Task cards, data blocks and isolated thread commands default to on. Thread isolation, follow-ups without mentions and history remain opt-in.
- Existing values are preserved. Users with 1.0.0 defaults can enable `native_task_cards` manually. Choose `reply_mode=follow` to keep top-level channel replies.
- Use Configure on the plugin card. For task cards, also enable Streaming Output and Show Tool Call Information in the AstrBot profile used by Slack.

### 新增

- 支持自动开线程、独立线程会话、免 @ 追问、内置命令别名和首次进入时的历史引用。
- 安装包附带默认和个人 Agent 两套 JSON 配置、对应的 Socket Mode Manifest 和中英文设置指南。
- 支持 👀 和 ❌ 反馈、Slack 原生处理状态与停止按钮，以及配置表情触发的任务。
- 支持读取 Slack 表格，并由当前 Slack 对话专用的工具发送可排序表格和四类图表。
- 任务卡片展示工具名称、进度与耗时，合并连续重复调用。频道消息和提及事件可按同一条原消息去重。

### Added

- Automatic threads, isolated conversations, follow-ups without a mention, command aliases and first-entry history.
- Default and personal agent JSON settings, matching Socket Mode manifests and bilingual setup guides in the release ZIP.
- Reaction feedback, native processing status and Stop, and configurable reaction tasks.
- Slack table input and a request-scoped tool for sortable tables and four chart types.
- Progress counts, timing and grouped tool calls on task cards. Deduplication across message and mention events for the same post.

### 内部调整

- 将流式输出和工具错误处理限定在 Slack 消息上，保留 AstrBot 的会话、追踪、历史和其他平台的发送逻辑。

### Changed

- Scoped stream handling and tool errors to Slack events. AstrBot continues to own sessions, tracing, history and delivery on other platforms.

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
