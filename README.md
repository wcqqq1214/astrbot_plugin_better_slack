<h1 align="center">Better Slack</h1>

<p align="center">
  让 AstrBot 在 Slack 中原生渲染 Markdown、渐进式流式输出、展示工具进度卡片并自动去重，无需改动主仓库。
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

任务进度卡片默认关闭，仅在已有线程（Thread）的流式回复中展示，可在以下任一位置开启：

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

## 原生 Markdown 与智能分片

- **所见即所得排版**：使用 Slack 原生 Markdown 格式发送内容，保留嵌套无序/有序列表、引用块、行内代码、链接以及 `<@U...>` 用户提及。
- **围栏感知拆分**：当单次回复或长代码超过 12,000 字符上限时，会在段落和换行边界自动分页；若代码围栏被拆跨多条消息，上一条会自动补全闭合，下一条保留语言标识与缩进重新开启。
- **混合图文与精准兜底**：图片与文字按原本出现顺序交错发送；仅在 Slack 因内容渲染为空而拒收某片段时对该片段降级纯文本，网络超时等状态不明的失败**不会盲目重发**，防止重复刷屏。

## 渐进式流式回复

- **线程原生流式 + 频道原地编辑**：在线程内优先启用 Slack 原生流式回复，内容随生成实时追加；在频道顶层回复或未开启流式权限的工作区中，平滑使用发帖后原地编辑呈现一致效果。
- **停顿刷新与顺序保证**：生成暂时停顿（例如等待工具调用结果）时按 1.5 秒节流刷新；当工具主动向用户发图或发送消息时，会先锁住并封口当前文本流、保持原线程上下文，再发送附件并继续后续内容，保证线程不跑偏、图文不乱序。

## 任务进度卡片

- **实时跟踪工具状态**：在线程流式回复期间实时展示每个工具的进行中、完成或失败状态（内部进度刷新不干扰对话追踪摘要）。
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
