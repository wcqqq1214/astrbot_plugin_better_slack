# Changelog

## [v1.0.0] - 2026-12-15

### 新增

- **Slack 原生 Markdown 渲染与智能分片**：支持使用 Slack `markdown_text` 与 `markdown` block 发送回复，完整保留嵌套列表、引用与 `<@U...>` 提及；超长回复按段落/换行边界拆分为 ≤ 12,000 字符分片，跨分片代码块自动闭合与续接，且仅对 `no_text` 拒收片段回退纯文本。
- **渐进式流式回复**：在已有 Slack 线程中启用原生流式接口（`chat.startStream` / `chat.appendStream` / `chat.stopStream`），频道消息及不支持原生流式的工作区平滑回退为 `chat.postMessage` / `chat.update` 原地编辑；直接工具消息与媒体发送前自动封口文本流并保持原线程上下文。
- **可选任务进度卡片（`native_task_cards`）**：在线程流式回复中实时展示工具调用进度（`plan` 任务卡片），支持 3 秒独立超时保护、限流合并、过期续期与紧凑文本进度降级；进度异常绝不阻塞工具或吞掉最终回复。
- **Slack 事件去重（`enable_event_dedup`）**：统一拦截 Webhook 与 Socket Mode 的重复 `event_id`，处理中重试返回 `503` 保留安全重试语义，处理失败或取消立即释放占位。
- **结构化工具报错（`enable_structured_tool_errors`）**：将直接消息投递失败、`send_message_to_user` 及常用内置计算机工具报错转为 `CallToolResult(isError=True)`，并与主仓库核心报错修复保持幂等共存；外挂加载/卸载时通过代数保护自动热绑定与恢复原始行为。

### Added

- **Native Slack Markdown & fence-safe splitting**: Render replies with Slack `markdown_text` and `markdown` blocks, preserving nested lists, quotes, and `<@U...>` mentions; split long replies under 12,000 characters while keeping code fences balanced across chunks, falling back to literal text only for `no_text` rejections.
- **Progressive streaming**: Stream threaded replies via `chat.startStream` / `chat.appendStream` / `chat.stopStream`, falling back cleanly to `chat.postMessage` / `chat.update` in-place edits for top-level channel messages or workspaces without native streaming; seal active text streams and retain thread context before direct tool sends and media.
- **Opt-in task progress cards (`native_task_cards`)**: Display live tool progress (`plan` cards) in threaded replies with isolated 3s request timeouts, rate-limit coalescing, single-shot card renewal, and compact in-place text fallback; progress failures never suppress final answers.
- **Event deduplication (`enable_event_dedup`)**: Deduplicate `event_id` across Webhook and Socket Mode deliveries, returning `503` while in flight and releasing failed/cancelled deliveries for safe retries.
- **Structured tool error reporting (`enable_structured_tool_errors`)**: Surface direct delivery failures, `send_message_to_user` failures, and built-in computer tool failures as `CallToolResult(isError=True)` idempotently alongside core fixes, with generation-guarded hot-binding and clean restore on plugin unload.
