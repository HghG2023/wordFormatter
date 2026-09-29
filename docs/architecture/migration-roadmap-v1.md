# WordFormatter 架构迁移路线 v1

## 1. 目的与约束

本路线把提交 `b97cec748a3b4cd796faebc54f46d836e128403f` 迁移到《目标架构 v1》。顺序是强约束：

```text
P0 全局安全门与发布状态机
  -> Capability 拆分与写范围门禁
  -> 性能与目标 Word 像素视觉回归
  -> Windows 本机 Web、人工复核与规范交付
  -> 金标评测平台
  -> 自研排版语义模型
```

不得为了展示 Web 或模型能力而提前跳过安全、作用域和发布门。每一阶段都必须保持已有受支持 DOCX 流程可回放，并通过明确的进入/退出条件。

本分支已经实现首个纵向切片：应用状态机、strict-selected 范围门、DeepSeek 混合 Provider、本机 Web、人工复核、标注采集和规范交付；其余阶段按本路线继续收敛。

## 2. 迁移策略

### 2.1 Strangler + 双轨验证

- 保留当前 pipeline 作为 `legacy-v1`，先在外层建立统一 Job/Result 和发布门。
- 新 Capability 按功能逐个接管；同一 fixture 可运行 legacy 和 new planner，比较 operation、canonical OOXML diff 和视觉结果。
- 新执行结果只有在 shadow/dual-run 验证达到门槛后才成为默认。
- 旧入口不再自行复制或发布文件，而是立即改为调用统一 release state machine。

### 2.2 兼容策略

- `SemanticDecision v1` 通过纯适配器进入 `SemanticDecisionEnvelope v2`，原始 hash 和内容保留。
- 现有 profile/config 提供到 `JobSpec v1 + capability config` 的迁移器；不长期维护双向同步。
- CLI 旧命令在一个明确弃用窗口内映射到新 Application Service，并输出弃用提示。
- Run report 老字段保留只读映射；所有新调用方只消费 `RunResult v3`。
- 模板包先保持格式不变，再把绑定能力逐项迁入 capability manifest。

### 2.3 功能旗标

建议旗标：

| 旗标 | 作用 |
|---|---|
| `release_state_machine_v3` | 唯一交付资格，第一阶段即默认开启 |
| `strict_capability_scope` | 写范围门禁，完成契约测试后默认开启 |
| `semantic_envelope_v2` | v1/v2 双读，逐步切换 v2 写出 |
| `streaming_refinement_plan` | 性能优化的 shadow/compare 开关 |
| `target_word_visual_gate` | 受控环境先 required，开发机可显式 unavailable |
| `local_web_worker_service` | 本机 Web 独立 worker 入口 |

安全门不得通过面向最终用户的普通配置关闭；开发豁免必须显式、带水印、`deliverable=false`。

## 3. 阶段 0：锁定基线与验收语料

### 目标

把当前可运行行为变成可比较、可回滚的基线，避免重构时只看单元测试。

### 交付物

- 固定提交、Python/依赖锁、Word 版本、字体和示例模板。
- 将基础、full dry-run、full apply 的 Job 输入和审计结果加入可重放 fixture。
- 将 50/100/300/1000 页性能生成器与结果 Schema 固化。
- 建立最低限度的保护对象 corpus：宏/签名、修订、批注、SDT、OLE、外部关系、复杂域、脚注尾注和 OMML。
- 统一 benchmark 中的阶段名称和测量边界；模型、确定性流程、Word/PDF 分开。

### 退出条件

- CI 可重现 `231 passed, 1 skipped` 基线，差异有解释。
- 基础三条入口有固定 RunResult、operation 和 package-diff 快照。
- 性能基准输出机器、版本、页数、字符、耗时、内存、intent、operation 和状态。

## 4. 阶段 1：P0 全局安全门与发布状态机

这是第一项业务实施工作，优先于代码拆分。

### 4.1 工作包 A：统一预检

- 在任何识别、规划和写入之前运行 ZIP/OOXML 安全检查。
- 生成保护对象 canonical inventory 和风险矩阵。
- 对未知高风险结构默认 `blocked`。
- 检查输入哈希在 plan/run 边界没有变化。

### 4.2 工作包 B：保护语义快照

- 为宏/签名、修订、批注、SDT、OLE、外部关系、复杂域、脚注尾注和公式定义 canonical form。
- 将“部件存在”“字节相同”“语义相同”区分成独立 gate。
- 未声明写权限时，前后 canonical diff 必须为空。

### 4.3 工作包 C：Word COM 安全

- 用预检清单取代 StoryRange 1–17 的盲目批量更新。
- 域 allowlist、逐域状态、总超时、异常分类和受监管的进程清理。
- update/save/export/quit 任一步失败都会进入 RunResult，不再吞异常后继续报告成功。

### 4.4 工作包 D：发布状态机

- 实现 `passed/review_required/blocked/failed` 和只读 `deliverable`。
- 旧 CLI、批处理和未来所有入口统一调用 release service。
- 工作区输出与最终交付目录物理分离。
- 禁止依据文件存在、操作成功数或某一个 integrity gate 发布。

### 4.5 验收门

- 未授权可见内容、媒体、保护对象语义变化为零。
- 新增 S0/S1 和未接受 S2 均为零。
- 人为制造所有 gate 失败时，最终交付路径均不存在。
- 域更新只影响 allowlist；每个域有明确结果。
- 连续处理 10 个文档后无残留 WINWORD 进程。
- 所有旧入口与新 Application Service 对状态和退出码一致。

### 4.6 回滚

若新验证器产生未知误报，可保留工作区并进入 `review_required/blocked`，但不得回滚到“跳过门禁后发布”。允许回滚验证算法版本，不允许回滚安全语义。

## 5. 阶段 2：Capability 拆分和写范围门禁

### 5.1 先建立契约，不先移动代码

先实现：

- `CapabilityManifest v1` Schema 与 registry。
- `JobSpec v1`、`Operation v2`、`RunResult v3`。
- `scope_policy=strict-selected`。
- 静态 plan gate 和执行后 canonical diff attribution。
- read dependency、write dependency、conflict、risk 和 change budget 语义。

现有插件先由 adapter 生成 manifest；契约稳定后再逐项搬迁。

### 5.2 建议迁移批次

| 批次 | 能力 | 原因 |
|---|---|---|
| 1 | heading style、paragraph style、typography | 目标清晰、适合验证严格选中和文本零变化 |
| 2 | table、image、formula | OOXML 部件和对象边界明确，可建立专属验证器 |
| 3 | caption、cross-reference、footnote/endnote | 需要关系决策与保护对象语义 |
| 4 | heading numbering、list、TOC | 会产生表示变化和域更新，风险更高 |
| 5 | front matter、header/footer、section、bibliography/appendix | 跨节、跨 Story 或复合依赖，最后迁移 |

实际 Capability ID 以 registry 盘点为准；每个批次都先补 manifest 和 golden fixture，再搬实现。

### 5.3 每项能力的 Definition of Done

- 独立包：manifest、schema、analyzer、planner、operations、validators、fixtures。
- 其余能力关闭时能独立 plan/run/verify。
- 每一个实际 OOXML 差异都在 write set 内，并可归因到 operation。
- read dependency 不产生写操作。
- 未选 write dependency 返回 `CAPABILITY_SCOPE_VIOLATION`。
- 冲突、越权、前置哈希和预算超限都有负向契约测试。
- legacy/new 双轨结果在批准的不变量下等价。

### 5.4 退出条件

- 集中式 `feature_plugins.py` 不再包含具体能力实现。
- `refinement/config.py` 不再承载各能力 Schema；只保留迁移入口或被移除。
- 公开 `capability list|describe` 与实际可端到端能力一致。
- import graph 没有违反七层依赖和强连通分量。

## 6. 阶段 3：性能、进度、恢复与像素视觉回归

### 6.1 性能优化顺序

1. 对 1000 页 profile 做 allocation/call graph，确认 plan 中的主要对象与扫描次数。
2. 建立一次性不可变 `DocumentFacts` 和按 manifest read set 的索引切片。
3. 合并各 Capability 的重复全文扫描和重复特征计算。
4. 将 intent/operation 生成改为流式或分块，并及时释放中间对象。
5. 以 input/config/capability/model hash 建立安全缓存。
6. 在能力边界引入受控并行；只有无共享写状态且结果排序确定时才能并行。

### 6.2 性能门

| 场景 | 门槛 |
|---|---|
| 典型 100 页预检/准备 | P95 <30 秒 |
| 300 页确定性规划+编译 | P95 <90 秒 |
| 300 页峰值内存 | <=512 MiB |
| 1000 页 | <15 分钟，或从明确 checkpoint 恢复 |
| 可重复性 | 相同输入、JobSpec 和版本产生相同 plan hash |

每次基准必须单独报告模型和 Word/PDF 时间，不得用更快模型或跳过视觉门掩盖确定性流程退化。

### 6.3 进度和 checkpoint

- `facts`、`semantics`、每 capability plan、`execution`、`word`、`visual` 都上报完成量。
- 每阶段提供 cooperative cancellation。
- 在 1000 页 fixture 的各 checkpoint 强制终止并恢复，最终输出与冷启动一致。
- checkpoint 以版本/hash 验证；不兼容时明确失效，不尝试猜测恢复。

### 6.4 视觉基线

- 选择正式支持的 Word 版本和字体镜像。
- 通过 Word COM 刷新 allowlisted fields、重新分页并导出 PDF。
- 逐页固定 DPI 渲染，建立 page/layout/pixel 三层差异。
- 差异区域映射回 capability/operation；未授权区域变化为 S1。
- 先在 nightly/专用 Windows runner 上 required，再扩展到发布候选门。

### 6.5 退出条件

- 所有性能门在固定硬件基线上连续多轮通过。
- 1000 页具备可观测进度、取消和恢复。
- 目标 Word 视觉 gate 对黄金文档稳定、可解释，误报率达到团队批准阈值。
- 视觉 gate 缺失或不可用时不得自动交付需要该门的任务。

## 7. 阶段 4：Windows 本机 Web、人工复核与规范交付

### 7.1 已实现的纵向切片

- `FormattingService.plan/run/verify/release` 与 SQLite 恢复状态。
- `pipeline_status` 与 `release_status` 正交状态机；工作区和交付目录物理分离。
- FastAPI + Jinja2 + 本地 HTMX；默认 loopback，非 loopback 且无认证时拒绝启动。
- 单 worker process，SSE 进度，独立幂等 cancel endpoint。
- “一键企业报告”“仅标题”“仅表格”及 Capability 配置。
- `ReviewItem v2`、append-only `ReviewDecision v1`、哈希绑定 `ReleaseApproval v1`。
- 正式 DOCX 与审计 ZIP；PDF 明确 `not_implemented`/501。

### 7.2 继续加固

- 将取消从阶段边界扩展为事实扫描、模型批次、Capability 和 Word COM 内部的 cooperative cancellation。
- 将当前 SQLite 单机恢复扩展为显式 checkpoint hash 链，进程崩溃后从最后可信阶段恢复。
- 为表格、图片、题注完善按稳定 source ID 的对象级覆盖预览。
- 将页面定位、前后渲染和像素差接入复核项 `preview_reference`。
- 用应用服务完全替换 legacy `process_one` 的独立交付逻辑。

### 7.3 明确取消的方向

- 不开发 PySide6 壳，不维护第二套桌面 UI 生命周期。
- 不生成 Agent Skill、Skill ZIP 或 AgentSkill Provider。
- 外部自动化统一使用本机 REST、CLI 或 Python SDK，不得绕过应用服务和发布门。

### 7.4 退出条件

- Web、CLI、SDK 对同一 corpus 的状态、plan hash、artifact hash 与交付资格一致。
- 刷新、Web 重启和 worker 崩溃后状态可恢复；源文件不被修改，界面不假报成功。
- 目标企业报告集一键直接通过率 >=90%，复核后可交付率 >=98%。
- capability registry 是文档、CLI help、UI preset 与配置表单的唯一来源。

## 8. 阶段 5：金标评测平台与成熟模型选型

### 8.1 数据治理先行

- 只有显式授权文档进入评测/训练流程。
- 默认不集中保存原文；优先保存脱敏特征、不可逆 hash、人工标签和最小复核 patch。
- 记录授权范围、保留期限、删除请求和用途（评测/训练分开）。
- 测试、运营与训练数据分区，严格防止评测集污染。

### 8.2 金标集设计

分层采样：

- 中文、双语。
- 技术报告、规范、制度、投标文档。
- 不同模板、标题体系、编号体系和复杂度。
- 正常、歧义、异常和分布外样本。
- 表题/图题、跨页关系、脚注尾注、公式和复杂域。

标签至少包含 role、level、relations、abstain、risk、可接受操作范围。双人标注和仲裁用于估计标签一致性。

### 8.3 Provider 比较

至少比较：

- 当前生产候选：固定版本 `deepseek-flash` + `deepseek-v4-pro` 路由。
- 一个经批准的 OpenAI 固定模型版本。
- 一个 DashScope/Qwen 固定模型版本。
- 一个可离线运行的本地候选。
- rules baseline 和 replay baseline。

统一记录角色 Macro-F1、标题/显式题注精度、层级准确率、关系绑定、ECE/Brier 等校准指标、弃权率、复核率、P50/P95 延迟、成本和隐私适配。

### 8.4 选型门

- 请求覆盖率和 source hash 匹配率 100%。
- 标题/显式题注精度 >=98%。
- 整体语义 Macro-F1 >=95%。
- 不确定和 OOD 样本必须弃权或进入复核。
- 版本、prompt、schema 和评测结果写入模型登记簿；禁止使用浮动 `latest`。

模型未达门槛时继续作为建议或 shadow，不得降低确定性门禁来“提高通过率”。

## 9. 阶段 6：自研排版语义模型

### Level 1：授权数据闭环

- 收集脱敏结构特征、人工金标和复核 patch。
- 原文默认不集中保存。
- 版本化数据 Schema、label ontology 和 consent lineage。
- 建立删除、纠错和数据漂移监控。

**升级门**：数据授权可审计、标签一致性达标、训练/评测无泄漏。

### Level 2：多任务分类器 shadow

训练文本与结构特征结合的模型，共同预测：

- block role。
- heading level。
- caption/target relations。
- abstention/OOD。
- calibrated confidence。

只在 shadow 模式记录结果，不影响排版计划。

**升级门**：在冻结金标和时间外验证集上稳定达到候选阈值，无关键子群退化。

### Level 3：候选生成器

- 自研模型生成高置信候选。
- 低置信、冲突或 OOD 交给成熟模型或人工复核。
- 决策仍进入相同 Envelope v2；下游不感知 Provider 差异。

**升级门**：整体产品质量不低于成熟模型主路由，成本/延迟有明确收益，错误能被弃权门捕获。

### Level 4：主 Provider

- 自研模型处理域内常规样本。
- 成熟模型只处理异常、低置信和分布外样本。
- 保留固定比例 shadow comparison 和回滚路由。

**升级门**：连续多个评测周期达到或超过成熟模型门槛；线上复核率、错误严重度、漂移和反馈闭环稳定。

### 永久约束

即使自研模型成为主 Provider，它也只能输出语义决策，不能直接生成 OOXML、修改正文或绕过 capability scope、operation executor 和 release gates。

## 10. 测试组合

| 层级 | 必需测试 |
|---|---|
| Contract | JobSpec、Manifest、Envelope、Operation、RunResult 的 Schema 与兼容性 |
| Capability | 独立启用、依赖、冲突、越权、预算、专属验证器 |
| Fidelity | authored/exact-visible/protected/media/relationship canonical diff |
| Model | 覆盖/hash、准确率、关系、校准、弃权、延迟、成本、隐私 |
| Executor | 前置哈希、事务、回滚、幂等、差异归因 |
| Word | allowlisted field、逐域状态、超时、异常、10 文档进程清理 |
| Visual | 固定 Word/字体/DPI 的逐页与布局回归 |
| Performance | 50/100/300/1000 页，阶段时间、峰值内存、恢复 |
| Interface | Web/CLI/SDK conformance，CSRF、路径穿越、SSE 重连与 worker 崩溃恢复 |
| Release | 任一 gate 失败都不产生最终交付物 |

## 11. 指标看板

### 质量

- 一键直接通过率。
- 人工复核后可交付率。
- S0/S1 发生率（目标为零）。
- S2 数量、接受率和根因。
- 每 capability 越权差异数（目标为零）。

### 模型

- 角色 Macro-F1、标题/题注精度、层级/关系准确率。
- 校准误差、弃权率、人工复核率。
- Provider/模型版本分布、延迟、成本和失败率。

### 系统

- 各阶段 P50/P95/P99 时间与内存。
- checkpoint 恢复成功率。
- Word/PDF 成功率、残留进程数。
- 视觉 gate 失败率和误报率。
- 工作区产物与最终交付物数量，二者状态不可混淆。

## 12. 风险登记

| 风险 | 触发信号 | 应对 |
|---|---|---|
| 门禁误报阻塞正常文档 | review/blocked 激增 | 保留工作区、细化 canonicalizer；不跳过门禁发布 |
| 拆包只改变目录不改变耦合 | capability 仍 import 其他实现 | import graph + contract-only 依赖门 |
| 性能优化改变输出顺序 | plan hash 不稳定 | 稳定排序、双轨 golden diff、确定性并行 |
| Word 版本/字体导致视觉漂移 | baseline 大面积变化 | 固定环境、按版本管理基线、环境不符则不可自动交付 |
| 模型升级悄然退化 | 指标或复核率变化 | 固定 revision、模型登记簿、shadow、快速回滚 |
| 训练数据越权 | consent lineage 缺失 | 默认不采集、用途隔离、删除机制、审计 |
| 旧入口绕过状态机 | 交付物与 RunResult 不一致 | 所有发布集中到唯一 release service |

## 13. 里程碑完成定义

| 里程碑 | 可以宣称的能力 | 不能提前宣称 |
|---|---|---|
| M1 安全内核 | 门禁失败不会交付，保护对象和域可审计 | 任意功能独立写范围已证明 |
| M2 Capability | 选择性排版及越权零变化可证明 | 长文档和像素验证已达标 |
| M3 性能/视觉 | 300/1000 页 SLO、目标 Word 视觉门 | 面向普通用户的一键产品成熟 |
| M4 产品入口 | 本机 Web/CLI/SDK 一致可用，人工最终批准可追溯 | 自研模型替代成熟模型 |
| M5 模型平台 | 成熟模型按金标和隐私选型 | 自研模型已成为主路由 |
| M6 自研模型 | 域内主 Provider，异常回退成熟模型 | 模型拥有写入或发布权限 |

## 14. 下一轮实施建议

下一轮在已完成纵向切片上优先处理：

1. 移除 legacy `process_one` 的直接 delivery 复制，使全部入口强制经过 `release`。
2. 把 Capability manifest 从当前内置 registry 扩展到 part/object/property 写集合与执行后差异归因。
3. 建立保护对象 canonical snapshot 与完整 S0/S1 gate。
4. 将 Word COM 改为域 allowlist、逐域报告和进程监督。
5. 为表格、图片、题注加入 source ID 级参数覆盖和预览。
6. 建立金标校准，验证 DeepSeek Flash/Pro 阈值，再考虑任何训练或自动激活流程。
