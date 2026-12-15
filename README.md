<h1 align="center">Better Slack</h1>

<p align="center">
  让 AstrBot 在 Slack 中按线程对话、流式回复、展示工具进度，直接发送表格和图表。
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
  <a href="#原生-markdown-与智能分片">Markdown</a> ·
  <a href="#渐进式流式回复">流式输出</a> ·
  <a href="#任务进度卡片">任务卡片</a> ·
  <a href="#事件去重与工具报错">去重与报错</a> ·
  <a href="#插件设置">插件设置</a> ·
  <a href="#常见问题">常见问题</a>
</p>

---

同时支持 **Socket Mode** 与 **Webhook Mode**，需要 **AstrBot 4.30.0+**。启用后即刻生效，停用或卸载自动恢复 AstrBot 原始 Slack 行为。

## 效果对比

| 体验维度 | 原生 Slack 适配器 | Better Slack |
| --- | --- | --- |
| **Markdown 排版** | 仅支持 `mrkdwn` 文本块，标题、嵌套列表容易格式错乱 | 原生 Markdown 渲染，完整保留列表缩进、引用、链接与 `@` 提及 |
| **长回复与代码块** | 单条超长容易被 Slack 拒收或破坏格式 | 按段落与换行拆分为 ≤ 12,000 字符分片，跨分片代码块自动闭合续接 |
| **回复方式** | 等整段生成完毕才一次发出 | 线程内原生流式输出，频道与受限工作区自动原地编辑消息 |
| **工具进度** | 调用工具期间无过程反馈 | 可选实时任务进度卡片，不支持时自动降级为原地更新的文本清单 |
| **重复消息** | 超时重推或并发投递会重复回复 | Webhook 与 Socket Mode 统一拦截重复事件，处理失败自动解锁重试 |
| **工具失败反馈** | 发图或工具执行失败时常返回普通提示语，容易误判为成功 | 结构化标记工具失败，模型与进度卡片均可准确感知失败状态 |

## 快速开始

### 安装与启用

1. 在 AstrBot 管理面板 **插件 → 安装插件** 中导入本仓库，或将项目放入 `data/plugins/astrbot_plugin_better_slack`。
2. 启用插件即可，**无需重启 AstrBot**——已在运行的 Slack 机器人会自动热升级。
3. 如需边生成边输出，请确认在 AstrBot **配置 → 对话设置** 中开启了 **流式输出（`streaming_response`）**。

### 开启任务进度卡片（可选）

任务进度卡片默认关闭，支持已有线程和自动创建的线程。开启流式回复后，可在以下任一位置启用卡片。

- **插件设置（推荐）**：开启 **启用 Slack 任务进度卡片（`native_task_cards`）**，保存并重载插件；或
- **Slack 平台设置**：勾选 **Slack 任务进度卡片**。

> [!NOTE]
> 在支持原生任务卡片的工作区中会渲染可折叠的进度卡片；若工作区暂未开放相关能力，插件会自动平滑切换为一条原地更新的文本进度清单，不影响最终回答。

<details>
<summary>查看 Slack App 权限与工作区兼容说明</summary>

| 功能范围 | 所需 Slack 权限 / 条件 | 说明 |
| --- | --- | --- |
| 原生 Markdown、智能分片、频道原地流式、事件去重 | 标准机器人权限（`chat:write` 等） | **Slack 免费版（Free）工作区即可使用**，不要求付费套餐 |
| 线程原生流式输出 | Slack Agents & AI Apps + `chat:write` + 线程回复 | 不支持时自动记忆并改用原地编辑消息，避免重复报错 |
| 原生任务进度卡片 | 工作区支持 `plan` 任务卡片 + 线程回复 | 被工作区拒绝时自动改为原地更新文本清单 |

</details>

## 在线程里工作

默认配置延续原有回复方式。想让频道里每个问题都有自己的上下文，可以先在插件设置里把 `reply_mode` 设为 `channel`，打开 `thread_sessions` 和 `thread_followups`，然后重载插件。

1. 在频道里发送「@机器人 请解释这段日志」。机器人在这条消息下开启线程。
2. 在同一线程里直接追问「给出修复步骤」。机器人只在自己发起或成功回复过的线程里免 @ 唤醒。通过定时任务发到线程的回复也算参与。提及其他用户时，插件不会自动加入。免 @ 追问中的普通单词（例如 `stop`）不会被插件当成命令。显式唤醒前缀和 @ 仍由 AstrBot 处理。参与记录按 Slack 客户端在内存保留最近 2,048 个线程。
3. 开启 `thread_commands` 后，在独立线程中可用 `!stats` 查看用量、`!stop` 停止该会话的任务、`!reset` 清空上下文、`!new` 新开对话。`!model 2` 对应 AstrBot 的 `provider 2`。这些别名沿用内置命令权限，共享群聊的重置和新建仍要求管理员权限。
4. 开启 `agent_status` 并订阅 [`agent_session_stopped`](https://docs.slack.dev/reference/events/agent_session_stopped/) 后，发起人还可点击原生停止按钮。插件仅向该用户在当前线程的运行回合请求停止。未订阅时 Slack 只显示处理状态。

### 会话范围与历史

- 按线程隔离会改变 AstrBot 会话 ID。频道使用 `C123~1712345678.123456`，按用户隔离的频道使用 `U123_C123~1712345678.123456`，私信使用 `U123_D123~1712345678.123456`。首问、追问和按会话 ID 延迟发送都指向同一线程。已有会话不会被迁移或清空。
- 如果原会话有专属覆盖设置，或新 ID 会切换配置文件，插件保留原会话，跳过该线程的隔离、历史补全和快捷命令。免 @ 追问和表情任务仍按原会话的配置和权限执行。需要隔离时，配置路由请同时覆盖原 ID 和线程 ID，例如 `work:GroupMessage:C123` 和 `work:GroupMessage:C123~*`。频道白名单可使用频道 ID，按完整会话 ID 匹配的白名单需包含目标线程。停用插件前请调整使用线程 ID 的定时任务。
- `thread_history_limit` 大于 0 时，仅在首次进入已有线程且 AstrBot 尚无上下文时调用一次 [`conversations.replies`](https://docs.slack.dev/reference/methods/conversations.replies/)。只读取首个返回页中早于本次请求的文字，每条最多 1,000 字符。作者 ID 和原文作为用户引用发送给模型，可能包含其他参与者发言。读取失败时照常回答当前问题。
- 插件为每个独立会话保存一个历史补全标记，不在标记中保存消息正文。首次请求已有上下文或成功执行了 `reset`、`new` 时也会记录。重载插件或重启 AstrBot 后，该会话不会重新导入旧消息。

### 表情任务与数据展示

在 `reaction_triggers` 中每行填一条规则，例如 `memo=请把这条回复整理成三项待办`。有人给本机器人发送的文字回复添加 📝 后，插件以点表情的用户身份，把任务和引用内容送回原线程。机器人自己的表情和其他机器人的操作会被忽略。白名单、权限及模型唤醒前缀继续生效。

打开 `native_data_blocks` 后，粘贴的 Slack 表格会按行列转成文本。可以要求「把本周每天的请求数画成柱状图」。支持工具调用的模型可通过 `slack_send_data` 在当前对话发送[可排序表格](https://docs.slack.dev/reference/block-kit/blocks/data-table-block/)或[柱状图、折线图、面积图和饼图](https://docs.slack.dev/reference/block-kit/blocks/data-visualization-block/)。Slack 明确拒绝渲染时自动发送文字版。普通 Markdown 保持原样。

### 新功能所需的 Slack App 配置

| 功能 | Bot Token 权限 | Bot Events |
| --- | --- | --- |
| 频道免 @ 追问 | `channels:history` 或 `groups:history` | 按需订阅 [`message.channels`](https://docs.slack.dev/reference/events/message.channels/) 或 [`message.groups`](https://docs.slack.dev/reference/events/message.groups/) |
| 历史补全 | 按会话类型授予 `channels:history`、`groups:history`、`im:history` 或 `mpim:history` | 无额外事件 |
| 👀 和 ❌ 反馈 | [`reactions:write`](https://docs.slack.dev/reference/methods/reactions.add/) | 无额外事件 |
| 表情触发任务 | [`reactions:read`](https://docs.slack.dev/reference/methods/reactions.get/) 和 `users:read` | [`reaction_added`](https://docs.slack.dev/reference/events/reaction_added/) |
| 原生状态与停止 | [`chat:write`](https://docs.slack.dev/reference/methods/agents.sessions.setStatus/) | `agent_session_stopped` |

按需授权，新增权限后在工作区重新安装 Slack App。仅订阅 `app_mention` 无法接收普通频道追问。

## 原生 Markdown 与智能分片

- **所见即所得排版**：使用 Slack 原生 Markdown 格式发送内容，保留嵌套无序/有序列表、引用块、行内代码、链接以及 `<@U...>` 用户提及。
- **围栏感知拆分**：当单次回复或长代码超过 12,000 字符上限时，会在段落和换行边界自动分页；若代码围栏被拆跨多条消息，上一条会自动补全闭合，下一条保留语言标识与缩进重新开启。
- **混合图文与精准兜底**：图片与文字按原本出现顺序交错发送；仅在 Slack 因内容渲染为空而拒收某片段时对该片段降级纯文本，网络超时等状态不明的失败**不会盲目重发**，防止重复刷屏。

## 渐进式流式回复

- **线程原生流式 + 频道原地编辑**：在线程内优先启用 Slack 原生流式回复，内容随生成实时追加；在频道顶层回复或未开启流式权限的工作区中，平滑使用发帖后原地编辑呈现一致效果。
- **停顿刷新与顺序保证**：生成暂时停顿（例如等待工具调用结果）时按 1.5 秒节流刷新；当工具主动向用户发图或发送消息时，会先锁住并封口当前文本流、保持原线程上下文，再发送附件并继续后续内容，保证线程不跑偏、图文不乱序。

## 任务进度卡片

- 卡片展示工具名称、已结束数、总数和耗时。连续调用相同工具时合并显示次数和累计执行时间，失败后下一次调用另起一行。卡片不展示参数或执行结果。
- **正文优先，绝不阻塞回答**：
  - 每次进度更新均有 3 秒独立超时保护；遇到限流或网络抖动会自动合并或跳过更新，**绝不卡住工具执行或吞掉最终正答**；
  - 若长时间运行导致原生流过期，会自动续期一次；生成中途取消或异常终止时，未确认任务会被封口标注为 `（状态未确认）`；
  - 文本进度降级模式下工具超过 8 项时会自动折叠早期完成计数，保持界面简洁。

## 事件去重与工具报错

- **Webhook 与 Socket Mode 统一去重**：对 Slack 投递事件自动缓存近期与处理中的事件编号（最多保留 10,000 条、10 分钟有效期）。
  - 同一事件仍在处理中遇到 Slack 重试时，Webhook 会返回 HTTP `503` 让 Slack 保留安全重试机会，既不漏消息也不并发双回复；
  - 若消息解析、入队失败或任务取消，会立即解除占位，后续重试可正常处理。
- **结构化工具报错**：仅在 Slack 消息触发的工具调用中，修正直接发图失败、直接发送工具（`send_message_to_user`）以及常用内置计算机工具（Shell、Python、文件读写）失败时仅返回普通文本或误填成功占位语的问题，让模型与进度卡片都能真实识别失败。

## 插件设置

| 配置项 | 默认值 | 说明 |
| --- | --- | --- |
| `enable_progressive_streaming` | `true` | 开启 Slack 原生 Markdown 渲染、12,000 字符智能分片与渐进式流式回复。 |
| `native_task_cards` | `false` | 在 Slack 线程回复中展示工具执行进度卡片（受限工作区自动降级文本清单）。 |
| `enable_event_dedup` | `true` | 对 Webhook 与 Socket Mode 收到的重复 Slack 事件进行去重。 |
| `enable_structured_tool_errors` | `true` | 将工具直接发消息失败及常见内置工具报错转为结构化失败结果。 |
| `reply_mode` | `follow` | `follow` 跟随已有线程，`channel` 在频道自动开线程，`always` 在频道和私信都开线程。 |
| `thread_sessions` | `false` | 每个线程独立管理对话和任务，保留按用户隔离的设置。 |
| `thread_followups` | `false` | 在参与过的频道线程里免 @ 追问。 |
| `thread_commands` | `false` | 在独立线程中启用 `!` 命令别名。 |
| `thread_history_limit` | `0` | 在独立线程中补充 0–20 条历史，0 表示关闭。 |
| `ack_reaction` | `false` | Agent 开始时加 👀，首次回复或结束时移除，失败时加 ❌。 |
| `agent_status` | `false` | 使用 Slack 原生线程处理状态与停止事件。 |
| `reaction_triggers` | `[]` | 表情名与任务的映射，每行一条。 |
| `native_data_blocks` | `false` | 读取 Slack 表格，提供当前对话专用的数据展示工具。 |

> 修改设置后，在 AstrBot 插件管理页重载插件即可生效。

## 常见问题

### 热安装、改配置或卸载后需要重启 AstrBot 吗？

不需要。插件加载时会自动升级已经在运行的 Slack 机器人实例；停用或卸载后会撤回注入的钩子并恢复官方原有行为。

### 为什么免费工作区也能用流式回复？

Slack 仅对线程原生流式和原生卡片有工作区特性限制；在免费工作区或频道顶层回复中，Better Slack 会自动切换为标准发帖加原地编辑方案，依然可以流畅渐进输出与原生 Markdown 排版。

### 可以与包含核心 Bug 修复的 AstrBot 版本共存吗？

可以。插件内的结构化报错处理具备幂等检查，遇到上游已经自带同类修复时不会重复上报报错块。

## 安全、说明与开发文档

- **隐私与日志**：流式恢复与进度卡片的异常日志仅记录脱敏状态原因，不记录消息正文或凭据。
- **协议与兼容**：基于 [AGPL-3.0](LICENSE) 协议开源；仅增强行为，卸载即复原。
- **开发与架构**：模块说明、Hook 生命周期机制、测试运行与发版流程见 [开发指南](https://github.com/wcqqq1214/astrbot_plugin_better_slack/blob/main/docs/development.md)。
