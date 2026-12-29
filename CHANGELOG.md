# Changelog

## [v1.1.3] - 2026-12-30

### 修复

- 修复启用 Better Slack 后，WebChat 等平台在部分 AstrBot 4.30.5 开发版上回复失败的问题。流式和普通回复均可正常通过，仍兼容从 `AgentInput` 读取事件的旧版 Core。
- Slack 的流式回复、任务进度和停止按钮共用本轮消息事件。热更新时停用旧版的事件判断逻辑，无需修改配置。
- 适配新版 Core 的流式发送统计，并补齐中英文配置说明。

### Fixes

- Fixed an `AgentInput.event` error that blocked WebChat and other platforms on newer AstrBot 4.30.5 builds. Both streaming and regular replies work with the separate event argument and with older Core releases.
- Slack streaming, progress cards and stop controls now share the event for the current turn. Hot upgrades retire the old dispatcher. Existing settings are preserved.
- Updated streaming delivery accounting and added English and Chinese settings labels.

## [v1.1.2] - 2026-12-16

### 修复

- 数字表格恢复原生显示和数值排序，图表坐标轴使用列名。
- 只需表格或图表时，发送后直接结束回复。需要继续分析或发送多张图时仍可接着处理。
- 添加 👀 超时后仍会尝试清理，避免回复结束后表情残留。
- Slack 客户端不再将完整 Webhook 事件写入日志。插件改用 metadata.yaml 注册，无需修改配置。

### Fixes

- Restored native tables with numeric sorting and labeled chart axes using column names.
- End the turn after delivering the requested table or chart, while allowing follow-up analysis and additional charts.
- Clear the 👀 reaction even when the add request times out.
- Keep raw webhook events out of Slack client logs and load plugin metadata from metadata.yaml. No configuration changes are required.

## [v1.1.1] - 2026-12-15

### 文档与配置提示

- 更新中英文 README、开发指南和插件简介，简化配置面板中的选项说明。
- 本次更新保留 v1.1.0 的功能和默认值，无需调整现有配置。

### Documentation and settings

- Updated both READMEs, the development guide and the plugin description. Shortened the labels and hints in the settings panel.
- Features and defaults are unchanged from v1.1.0. No configuration changes are required.

## [v1.1.0] - 2026-12-15

### 升级说明

- **默认行为升级**：新安装默认在频道自动开线程（`reply_mode=channel`），私信直接回复；任务卡片、原生表格图表与独立线程快捷命令默认开启；线程隔离、免 `@` 追问与历史补全保持按需开启。
- **平滑保留旧配置**：已有配置不会被覆盖。若从 `1.0.0` 升级并保留了当时默认值，需手动开启 `native_task_cards`；希望继续在频道顶层回复可将 `reply_mode` 设为 `follow`。
- **配合设置**：在插件卡片的「配置」中调整选项。使用任务进度卡片需在 Slack 所用的 AstrBot 配置文件中开启「流式输出」和「输出工具调用信息」。

### Upgrade notes

- **Updated defaults**: Fresh installs start threads in channels (`reply_mode=channel`) and reply directly in DMs. Task cards, native data blocks and isolated thread commands default to on; thread isolation, unmentioned follow-ups and history quoting remain opt-in.
- **Existing configs preserved**: Saved settings stay untouched. Users upgrading with `1.0.0` defaults can enable `native_task_cards` manually, or set `reply_mode=follow` to keep top-level channel replies.
- **Companion settings**: Configure options from **Configure** on the plugin card. For task cards, also enable **Streaming Output** and **Show Tool Call Information** in the AstrBot profile used by Slack.

### 新增

- **线程会话与上下文**：支持频道自动开线程、独立线程会话、免 `@` 追问、`!stop` 等快捷命令别名以及首次进入线程时的历史消息引用。
- **反馈与交互控制**：支持 👀 / ❌ 处理表情反馈、Slack 原生处理状态与停止按钮，以及可配置的表情触发任务（`reaction_triggers`）。
- **原生表格与图表**：支持解析收到的 Slack 表格，并为当前对话提供 `slack_send_data` 工具发送可排序表格与折线图、柱状图、面积图、饼图。
- **开箱配置与文档**：发行压缩包内置默认 JSON 配置、Socket Mode Manifest 与中英文开发指南。
- **卡片与去重增强**：任务进度卡片支持显示工具名称、实时进度与耗时，合并连续重复调用；频道消息与提及事件可按原消息统一去重。

### Added

- **Thread conversations & context**: Automatic channel threads, isolated thread sessions, unmentioned follow-ups, command aliases (`!stop`, etc.) and first-entry thread history quoting.
- **Feedback & controls**: Reaction status feedback (👀 / ❌), native processing status with a Stop button, and configurable reaction-triggered tasks (`reaction_triggers`).
- **Native tables & charts**: Slack table input parsing and the request-scoped `slack_send_data` tool for sortable tables and line, bar, area and pie charts.
- **Bundled onboarding assets**: Default JSON config, Socket Mode app manifest and bilingual guides included in the release archive.
- **Richer cards & dedup**: Progress counts, elapsed timing and grouped consecutive tool calls on task cards, plus deduplication across message and mention events for the same post.

### 内部调整

- **精准作用域收敛**：将流式输出与结构化工具报错 Hook 严格限定于 Slack 事件，完整保留 AstrBot 在会话管理、追踪、历史与其余平台上的原生发送逻辑。

### Changed

- **Scoped Slack hooks**: Scoped stream handling and structured tool errors strictly to Slack events while leaving AstrBot in charge of sessions, tracing, history and other platforms.

### 修复

- **免 `@` 与表情触发隔离**：免 `@` 追问与表情任务不再误触内置命令；频道配置独立 Profile 时仍可在原会话正常追问与触发表情任务。
- **历史去重与定时追问**：线程历史仅在首次进入时引用一次，重载、重置或新建对话后不会重复导入；定时消息成功发往线程后也支持继续追问。
- **日志文本误判**：读取以 `Error:` 开头的普通日志正文时，文件工具不再误报为工具执行失败。

### Fixed

- **Follow-up & reaction isolation**: Kept unmentioned follow-ups and reaction tasks separate from command matching and working under custom channel profiles.
- **One-time history & scheduled threads**: Preserved one-time thread history across reloads, resets and new conversations, and enabled follow-ups after successful scheduled thread posts.
- **Plain log false positives**: Stopped treating ordinary file content beginning with `Error:` as a file-read execution failure.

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
