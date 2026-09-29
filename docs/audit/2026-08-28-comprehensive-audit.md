# WordFormatter 全面审计报告（2026-08-28）

## 1. 结论

本次审计对象是仓库 `HghG2023/wordFormatter` 的 `feat/2026-08-11` 分支，审计基线为提交 `b97cec748a3b4cd796faebc54f46d836e128403f`。仓库已以单分支方式克隆到 `D:\project\wf-260828`，`origin`、分支、HEAD 和干净工作树均已核对。

当前代码已经具备一条可运行的 DOCX 原位排版链路，并且有一些值得保留的工程基础：Provider 中立的语义决策契约、输入/响应哈希、OOXML 原位事务、样式依赖导入、操作注册表、内容与媒体完整性检查、审计产物和原子发布。基线测试也全部通过。

但它还不能被定义为“默认高保真、可独立选功能、可安全一键交付”的产品内核。主要原因是：

1. 发布资格不是统一状态机，旧入口可在 `review_required` 时仍复制交付文件。
2. Word COM 会宽泛更新所有 StoryRange 中的域并吞掉逐 Story 异常，没有域级 allowlist、结果清单和强制清理验收。
3. 当前插件只有名称、依赖和粗粒度能力声明，没有读/写集合、风险、冲突、变更预算和验证器契约，因此“只改标题，其他不变”无法被机器证明。
4. 保护对象检测与保护语义验证没有形成统一的、默认拒绝的全局门禁；修订、批注、SDT、OLE、外部关系、复杂域、脚注尾注和公式仍存在完整性盲区。
5. 300 页实测约 230 秒、峰值 728 MiB，已同时失败于时间和内存目标；1000 页约 12.7 分钟、峰值 2.39 GiB，虽在 15 分钟内结束，但没有可恢复检查点。
6. 默认示例没有执行目标 Word 版本的逐页像素门；“内容完整性通过”与“所有可见文本字面完全相同”目前也不是同一个断言。
7. `feature_plugins.py`、`workflow/compile.py` 和 `refinement/config.py` 已成为变化热点；占位 PDF、Rebuild Renderer 和薄 facade 仍暴露出超出实际支持面的印象。

因此，本报告建议先完成 P0 全局安全门、发布状态机和能力写范围门禁，再做插件拆分、性能/视觉回归、本机 Web，最后建设金标评测与自研模型闭环。现阶段不应以 `231 passed` 或 81% 分支覆盖率替代业务准确率和高保真证明。

### 1.1 2026-09-29 实施进展

本报告的发现保留为基线证据，不因后续实现而改写历史结论。`feat/2026-09-29` 已完成第一条产品纵向切片：`FormattingService.plan/run/verify/release`、双状态发布机、工作区/交付区隔离、`strict-selected` RenderTree/Refinement 门、Capability registry、DeepSeek Flash/Pro + Rules 分类、append-only 人工复核、本机 FastAPI/Jinja2/HTMX 工作台、SQLite 恢复状态、DOCX + 审计 ZIP 规范交付和 PDF 501 契约。

仍未关闭的核心风险包括：所有保护对象的 canonical 语义门、Word COM 逐域 allowlist、执行后完整 part/object/property 差异归因、目标 Word 像素回归、长文档 SLO/checkpoint，以及 legacy `process_one` 的交付路径统一。因此当前实现仍必须依赖人工最终确认，不能把“文件生成”解释为安全门全部完成。

## 2. 审计范围与证据等级

### 2.1 正式范围

- 输入：DOCX，高保真原位排版。
- 场景：中文或双语企业技术报告、制度、规范、投标文档。
- 链路：输入事实、语义决策、Tree、Capability/Refinement、RenderTree、OOXML、Finalizer、验证与发布。
- 接口：CLI、Python API、批处理、模板和 Windows 本机 Web；不交付 Agent Skill。
- 非目标：本次不重写业务代码；PDF/OCR 输入和 Rebuild Renderer 不进入 v1 正式支持面。

### 2.2 证据等级

| 等级 | 含义 | 本次使用方式 |
|---|---|---|
| E1 | 在本机目标提交上实测 | 测试、覆盖率、CLI 示例、Word COM、性能基准 |
| E2 | 目标提交源代码或测试中的直接证据 | 入口、门禁、插件、Provider、Finalizer、完整性实现 |
| E3 | 文档或设计声明 | 用于理解意图，不作为“已经实现”的证明 |
| E4 | 邻近工作树中的实验代码或历史报告 | 仅作为风险线索；不复制、不合并、不当作本分支事实 |

`D:\project\wordformate-0811` 中的未提交 Skill、本地模型 Provider 和审计材料仅按 E4 处理。本次没有把其中任何实现复制或合并到目标仓库。

## 3. 可复现基线

### 3.1 仓库与测试

| 项目 | 结果 |
|---|---|
| clone | `--branch feat/2026-08-11 --single-branch` |
| HEAD | `b97cec748a3b4cd796faebc54f46d836e128403f` |
| remote | `https://github.com/HghG2023/wordFormatter.git` |
| branch | `feat/2026-08-11`，跟踪同名远端分支 |
| `compileall` | 通过 |
| pytest | `231 passed, 1 skipped in 32.91s` |
| 分支覆盖率 | 81%（14,695 statements；5,686 branches） |
| `git diff --check` | 通过 |
| Word COM 标记测试 | `1 passed, 231 deselected in 7.60s` |

覆盖率的平均值掩盖了高风险边界：Word COM finalizer 约 31%，field validation 约 67%，template semantic validator 约 57%，DOCX rebuild renderer 约 16%，PDF compiler 为 0%。这正是不能用总覆盖率替代业务安全证明的例子。

复现命令：

```powershell
python -m compileall -q src\document_engine
python -m pytest -q
python -m pytest -q --cov=src/document_engine --cov-branch --cov-report=term-missing:skip-covered
git diff --check
$env:WORDFORMATTER_RUN_WORD_COM_TESTS='1'
python -m pytest -q -m windows_word
```

### 3.2 正式入口烟测

| 流程 | 结果 | 关键事实 |
|---|---|---|
| enterprise rules-only | `review_required` | 生成工作区 DOCX；1 项复核 |
| full refinement dry-run | `review_required` | 20 个 intent；不生成输出 DOCX |
| full refinement apply | `review_required` | 69 个成功操作、0 个失败；生成工作区 DOCX |

完整 apply 的两个 refinement 复核项为 `toc_anchor_not_unique` 和 `image_low_effective_dpi`；另有一个保留语义角色复核项。结构完整性和媒体字节检查通过，但视觉回归因配置关闭而显示 `skipped`，域结果由 `update_on_open` 处理，报告明确表示未刷新、未重新分页、未导出 PDF。

这组结果证明“能生成 DOCX”与“有资格成为最终交付物”必须分开：当前文件可以存在于工作区，但状态仍是 `review_required`。

### 3.3 长文档性能

基准使用仓库的 `tests/performance/benchmark_refinement_pipeline.py`，结果位于本地忽略目录 `output/audit-20260828/benchmarks`。时间包含确定性流程，不把模型和 Word/PDF 时间混入。

| 页数 | 可见字符 | 总耗时 | 峰值 Python 内存 | intents | operations | Refinement plan |
|---:|---:|---:|---:|---:|---:|---:|
| 50 | 105,440 | 58.65 s | 123.99 MiB | 5 | 117 | 50.93 s |
| 100 | 210,880 | 97.40 s | 245.84 MiB | 7 | 227 | 88.18 s |
| 300 | 632,643 | 230.48 s | 728.28 MiB | 21 | 679 | 209.20 s |
| 1000 | 2,108,831 | 763.56 s | 2,447.55 MiB | 70 | 2,261 | 695.22 s |

结论：

- 300 页失败于“小于 90 秒、峰值不高于 512 MiB”两项目标。
- 1000 页在 15 分钟内完成，但峰值内存约 2.39 GiB，且长规划阶段没有阶段性进度、取消点或可恢复检查点。
- Refinement plan 占总耗时约 87%–91%，是首要优化对象；OOXML compile 不是主瓶颈。
- 内存随页数近似线性增长，约 2.4 MiB/页，说明全量库存、特征、中间 intent/operation 或重复派生对象仍被同时保留。

### 3.4 代码规模与集中度

目标提交包含 206 个 Python 文件、约 25,840 行物理 Python 代码。变化热点包括：

| 文件 | 行数 | 风险 |
|---|---:|---|
| `src/document_engine/refinement/feature_plugins.py` | 1,705 | 19 项能力集中于同一文件，跨功能修改冲突高 |
| `src/document_engine/workflow/compile.py` | 1,003 | 编排、门禁、输出和报告职责集中 |
| `src/document_engine/quality/refinement_integrity.py` | 944 | 完整性规则集中且与执行产物耦合 |
| `src/document_engine/renderer/style_importer.py` | 886 | OOXML 样式迁移风险面大 |
| `src/document_engine/refinement/config.py` | 754 | 所有能力配置和产品策略集中 |
| `src/document_engine/recognition/providers/openai_compatible_provider.py` | 687 | Provider、HTTP、安全和解析职责偏重 |
| `src/document_engine/cli/main.py` | 504 | 新旧入口并存，状态语义易漂移 |

`compileall` 和完整测试没有暴露 Python 导入循环；但集中式 config/compiler/plugin 文件形成了架构层面的双向知识依赖。后续 CI 应生成导入图，并把跨层反向依赖与强连通分量设为门禁。

## 4. 当前正式链路

按正式入口追踪，当前链路可概括为：

```text
DOCX ZIP/OOXML
  -> body-order source facts / native inventory
  -> feature extraction + rules + optional semantic provider
  -> decision resolver / hierarchy builder
  -> immutable tree + source references
  -> template bindings + refinement plugins
  -> intents / operations + RenderTree
  -> in-place OOXML compiler transaction
  -> field finalizer (update-on-open or Word COM)
  -> structural/content/media/template/optional visual checks
  -> run report + atomic output
```

### 4.1 已具备的正式能力

- DOCX 原位读取和写入、源对象引用与顺序保持。
- 规则识别，以及 OpenAI/DashScope/OpenAI-compatible 等 Provider 抽象。
- 请求/响应哈希和结构化响应校验。
- 模板包和样式依赖导入。
- Refinement intent、operation registry、冲突处理和幂等执行基础。
- 内容、媒体、关系和模板验证基础。
- dry-run、工作区输出、审计 JSON/报告和原子替换。

### 4.2 条件能力

- Word COM 域刷新、重新分页和 PDF 导出：仅 Windows + Word + pywin32 可用。
- 页面视觉验证：依赖配置、渲染器和基线；默认示例没有执行。
- 云模型语义识别：依赖凭据、网络、模型兼容性和隐私策略。
- AgentSkill provider：基线曾有保留适配器；`feat/2026-09-29` 已删除该入口和测试。

### 4.3 占位或不应进入 v1 的入口

- `src/document_engine/input/pdf_adapter.py`：PDF 输入占位。
- `src/document_engine/renderer/pdf_compiler.py`：未支持。
- `src/document_engine/renderer/docx_rebuild_renderer.py`：仍会产生 table/node placeholder 表示，不能宣称高保真。
- `src/document_engine/recognition/llm_fallback.py` 以及多个两行 facade：未形成可独立交付的能力。
- CLI 中保留的 PDF 路径：应从 v1 公共 surface 移除或明确返回 `UNSUPPORTED_INPUT_KIND`。

## 5. 严重度定义

| 等级 | 定义 |
|---|---|
| P0 | 可能产生未授权内容/保护对象变化、错误交付、不可逆破坏或安全边界绕过；发布前必须修复 |
| P1 | 使核心产品目标不可达，或在常见企业文档上导致显著错误、不可用或不可运营 |
| P2 | 影响可维护性、可诊断性、兼容性或次要场景，已有规避方式 |
| P3 | 文档、命名、开发体验和长期一致性问题 |

## 6. 发现清单

### AUD-P0-001：发布资格不是唯一真相源

- **证据位置**：`src/document_engine/workflow/compile.py` 的最终状态组装与原子输出；`src/document_engine/cli/main.py::process_one` 的旧式 delivery 复制逻辑；本次 full apply 在 `review_required` 状态下仍生成工作区 DOCX。
- **影响**：调用方如果以“文件存在”或“操作无失败”判定成功，就可能把需要复核的文件复制、标记或发送为最终交付物。
- **复现**：运行 full refinement apply；观察 `styled.docx` 已存在而 RunResult 为 `review_required`。
- **建议边界**：引入不可绕过的发布状态机；只有 `deliverable=true` 且所有 required gate 为 passed 才能进入交付目录。旧入口必须调用同一 Application Service，不得自行复制。
- **验收用例**：人为制造 S1/S2、视觉门失败、域刷新失败和 `review_required`；断言工作区可保留，但最终路径不存在，CLI/SDK/桌面端/批处理给出一致状态与退出码。

### AUD-P0-002：Word COM 的域更新范围过宽且错误被吞没

- **证据位置**：`src/document_engine/renderer/finalizers/word_com.py` 的 worker 遍历 StoryType 1–17、调用 `story.Fields.Update()`，并对每个 Story 使用宽泛 `except Exception: continue`；随后更新 document fields、TOC、分页、保存和 PDF。
- **影响**：复杂域、外部链接、嵌套域或非目标 Story 可能被意外刷新；部分 Story 更新失败仍可能被报告为整体成功。清理异常被吞没也会掩盖残留 WINWORD 进程。
- **复现**：构造含外部 LINK/INCLUDETEXT、嵌套 IF、页眉页脚和脚注域的文档，使一个 Story 更新失败，检查报告是否能定位到具体域。
- **建议边界**：先扫描域并按 `(part, story, field_type, instruction_hash)` 建立 allowlist；逐域执行、逐域报告；危险/未知域默认不更新；关闭失败必须成为 gate 结果。
- **验收用例**：允许 TOC/PAGE/NUMPAGES，拒绝或复核 LINK/INCLUDETEXT/DDE 等；每个域都有 status/reason；连续处理 10 个文档后基线之外无残留 WINWORD 进程。

### AUD-P0-003：保护对象未形成统一的语义完整性门

- **证据位置**：`src/document_engine/refinement/native_inventory/scanner.py` 检测宏、签名、修订、SDT、OLE、批注范围等高风险结构；`src/document_engine/refinement/orchestrator.py::_global_blockers` 只统一阻止文档保护、签名、宏和损坏嵌套域；`src/document_engine/quality/refinement_integrity.py` 的完整性检查没有覆盖所有对象的语义等价。
- **影响**：对象可能仍存在、字节或关系计数也未变化，但其锚点、范围、指令、状态或绑定语义已变化；这会产生“完整性通过”的假阳性。
- **复现**：建立修订跨段落、嵌套 SDT、批注范围、OLE、外部关系、复杂域、脚注尾注和 OMML 公式夹具，分别运行只标题/只表格/全量模式，比较对象级语义快照。
- **建议边界**：不可变事实内核为每类保护对象建立 canonical snapshot；未声明写权限时做前后零变化断言；未知对象默认 `blocked`，而不是仅记录 risk。
- **验收用例**：上述对象的 ID、关系、范围、指令、绑定和载荷哈希均保持；任何未授权差异产生 S0/S1 并阻止发布。

### AUD-P0-004：没有可执行的 Capability 写范围门禁

- **证据位置**：`src/document_engine/refinement/plugin.py::RefinementPlugin` 仅声明 `name`、`depends_on`、`capabilities` 与 analyze/plan/validate；`src/document_engine/refinement/orchestrator.py` 负责启用和拓扑排序，但没有 manifest version、配置 Schema、read/write set、冲突、风险、操作白名单或对象级预算。
- **影响**：“仅标题”只能靠插件行为自律，无法证明其他 OOXML 部件、对象和属性未变化；依赖插件也可能产生隐式写入。
- **复现**：只启用一个插件，收集全部 operation 及最终 package diff；当前没有通用契约可以判定某一写操作是否越权。
- **建议边界**：实施 `CapabilityManifest v1`、`scope_policy=strict-selected` 和 operation provenance；执行器在执行前做静态授权、执行后做实际差异归因。
- **验收用例**：未选择能力只能读；需要写依赖但未显式选择时返回 `CAPABILITY_SCOPE_VIOLATION`；恶意或错误插件写未声明属性时在执行前被拒绝。

### AUD-P1-001：Refinement 规划阶段无法满足长文档 SLO

- **证据位置**：本次 50/100/300/1000 页实测；`src/document_engine/refinement/feature_plugins.py` 的多个插件各自遍历文档事实并产生中间结构。
- **影响**：300 页同时失败时间和内存目标；桌面端表现为长时间无反馈，批处理并发会放大内存压力。
- **复现**：运行仓库性能基准；300 页约 230.48 秒/728.28 MiB，1000 页约 763.56 秒/2,447.55 MiB。
- **建议边界**：共享一次性不可变 inventory/index；插件按 read set 订阅切片；缓存以 input/config/capability/model hash 为键；分块/流式地产生计划；限制在内存中的重复文本和 XML 对象。
- **验收用例**：100 页预检/准备 P95 <30 秒；300 页确定性规划+编译 P95 <90 秒、峰值 <=512 MiB；不同能力组合的输出与优化前金标等价。

### AUD-P1-002：1000 页任务没有取消、进度和恢复契约

- **证据位置**：1000 页实测中 planning 单阶段约 695 秒；没有中间进度、可恢复 checkpoint 或阶段预算报告。
- **影响**：进程崩溃、模型/Word 超时或用户取消都会丢失整段工作；桌面端会看似卡死。
- **复现**：在 1000 页 planning 中途终止进程，无法从明确 checkpoint 恢复。
- **建议边界**：每个 pipeline stage 和 capability 建立持久 checkpoint；保存输入/配置/代码/模型哈希；支持 cooperative cancellation 和从最后有效阶段恢复。
- **验收用例**：在各阶段随机终止并重启，输出与冷启动一致；状态报告最近 checkpoint、剩余能力和失效原因。

### AUD-P1-003：当前视觉报告不能作为发布级像素门

- **证据位置**：`src/document_engine/quality/visual_regression.py:12-37` 只比较 PDF 页数；虽然生成 48 DPI thumbnail，但没有读取或比较这些图片，临时目录退出后即删除。`scripts/compare-rendered-pages.py:31-60` 能计算像素差，但 `status` 只取决于两组页数相等，存在 changed pages 时仍返回 `passed`。正式 workflow 没有调用该脚本。本次 full apply 的 visual regression 还因配置关闭而为 `skipped`，update-on-open 没有刷新域和重新分页。
- **影响**：即使结构、文本和媒体检查通过，或者视觉报告显示 `passed`，仍可能存在分页漂移、孤行、遮挡、表格溢出、图片裁切或非零像素差。
- **复现**：给 `compare-rendered-pages.py` 两组页数相同但像素不同的 PNG；报告会列出 changed pages，但顶层 `status` 仍为 `passed`。在 full apply 不开启 visual regression 时，工作区结果照常生成。
- **建议边界**：受支持的 Windows/Word 版本必须渲染逐页基线与结果；对文本/表格/图形建立区域掩码和阈值；页面数变化、裁切、溢出和非授权区域像素变化为硬门。
- **验收用例**：固定 Word 版本、字体包和 DPI；黄金文档逐页差异可复现；允许变化只落在 capability 声明的视觉区域。

### AUD-P1-004：“内容完整性通过”未等同于字面可见内容零变化

- **证据位置**：本次 full apply 的 exact visible/literal hash 前后不同，但业务语义哈希与预期一致；编号和域生成文本属于当前允许的结构表示变化。
- **影响**：产品口号“内容不能变”容易被不同层解释为 OOXML 文本、Word 可见文本、业务正文或渲染结果，造成错误验收。
- **复现**：运行含编号迁移/域的 full profile，对比 exact visible hash 与 business semantic hash。
- **建议边界**：明确三类不变量：`authored-content`、`exact-visible`、`protected-semantics`。默认不做标点、空白、正文清洗；编号迁移只有显式选择、视觉等价和完整性通过时才允许。
- **验收用例**：只标题/只表格默认 exact-visible 为零变化；选择编号能力时，只有授权的 generated representation budget 可变化，业务内容与保护语义仍为零变化。

### AUD-P1-005：集中式插件和配置阻碍独立演进

- **证据位置**：`refinement/feature_plugins.py` 1,705 行、`refinement/config.py` 754 行；19 项插件共享同一实现文件和集中配置。
- **影响**：一个能力的修改容易触碰其他能力；无法分别版本化、测试、声明依赖或按风险发布。
- **复现**：追踪任一能力从配置到 plugin 到 compiler；需要同时理解集中 config、orchestrator、operation registry 和 compile。
- **建议边界**：每项能力迁入独立包，包内包含 manifest、schema、analyzer、planner、operations、validator 和 fixtures；公共层只持有抽象契约。
- **验收用例**：删除/禁用任一能力包，内核和其他能力测试仍通过；能力包拥有独立 contract suite 和版本。

### AUD-P1-006：Provider 可替换性有基础，但缺少产品级路由和降级语义

- **证据位置**：`src/document_engine/recognition` 下已有 rules、file replay、callback、OpenAI、DashScope、OpenAI-compatible、composite 和 AgentSkill 相关适配；OpenAI-compatible 实现含结构校验、响应尺寸限制、HTTPS/loopback 约束与脱敏基础。目标分支没有正式的本地进程 Provider 和统一隐私路由。
- **影响**：敏感文档无法用同一 JobSpec 强制离线；不同 Provider 的超时、重试、弃权、降级、成本和模型版本可能被调用方各自解释。
- **复现**：比较 provider 构造和 CLI 配置；无法声明“机密文档禁止云调用”和“低置信只复核、不自动落回规则写入”的统一策略。
- **建议边界**：统一 `DecisionProvider` 契约和 `ModelPolicy`；由应用服务根据隐私、任务、SLO 和质量门路由；Provider 只返回决策包，不持有写入权限。
- **验收用例**：相同录制请求可在规则、文件回放、宿主 Agent、本地进程和 OpenAI-compatible 间重放；请求覆盖率和 hash 匹配率 100%；禁云策略下网络调用为零。

### AUD-P1-007：语义决策 v1 不能完整表达关系、不确定性和校准

- **证据位置**：当前 recognition contract 以块角色/层级为主；复杂题注绑定、引用关系、候选集合、弃权理由和校准来源需要靠外部约定。
- **影响**：模型被迫做过度确定的分类；错误关系会在确定性执行阶段被放大。
- **复现**：构造题注同时邻近两张图、跨页表题、孤立编号标题或双语标题；现有响应难以同时表达候选、关系和 abstain。
- **建议边界**：增加 `SemanticDecisionEnvelope v2`，保留 v1 无损兼容；所有决策包含 source hash、model identity、confidence calibration、abstention 和关系边。
- **验收用例**：v1 响应适配后结果不变；歧义样本必须弃权或进入复核，不因默认 top-1 自动写入。

### AUD-P1-008：缺少按业务准确率验收的金标集与数据闭环

- **证据位置**：现有测试以单元、契约和工程完整性为主；没有按企业报告域统计标题精度、层级准确率、关系绑定、Macro-F1、校准和弃权率的版本化评测集。
- **影响**：无法科学选择成熟模型，也无法判断自研模型是否可替代；覆盖率提升不等于真实文档正确率提升。
- **复现**：尝试从当前 CI 获取各 Provider/模型版本在固定金标集上的上述指标，当前没有统一产物。
- **建议边界**：建立脱敏、授权、版本化金标集和离线 eval runner；固定 prompt/schema/model/version 和成本延迟；结果进入模型登记簿。
- **验收用例**：标题/显式题注精度 >=98%，整体语义 Macro-F1 >=95%；输出置信度通过校准门；回归有按文档类型的置信区间。

### AUD-P1-009：模板、CLI、SDK、Skill、桌面端和批处理没有共用一个 Job/Result 契约

- **证据位置**：`cli/main.py` 新旧命令并存，批处理和模板构建有各自参数；当前不存在 `FormattingService.plan/run/verify(JobSpec)`、`CapabilityManifest` 和 `RunResult v3`。
- **影响**：不同入口会出现功能、默认值、状态码、隐私策略和交付资格漂移；Skill 或桌面端容易复制引擎逻辑。
- **复现**：对照 rules-only CLI、full profile、legacy `process_one`、template build 和 provider 配置，参数与结果形状不统一。
- **建议边界**：所有入口只做适配，统一调用 application service；JobSpec 和 RunResult 可序列化、可版本化、可回放。
- **验收用例**：同一 JobSpec 经 Python、CLI、桌面端和 Skill 提交，plan hash、operation hash、gate 结果和交付资格一致。

### AUD-P2-001：正式支持面与占位入口不一致

- **证据位置**：PDF adapter/compiler、DOCX rebuild renderer 的 placeholder、`llm_fallback.py` 和多个空 facade。
- **影响**：用户和 Agent 可能选择看似可用但无法高保真实现的路径；测试/文档负担扩大。
- **复现**：枚举公共模块和 CLI help，对照可端到端验收能力。
- **建议边界**：v1 公开能力只保留 DOCX 原位排版；其他入口移入 `experimental` 或直接明确 unsupported，不得静默降级。
- **验收用例**：公开 capability list 与端到端受支持矩阵完全一致；未支持输入在预检阶段失败且不生成伪结果。

### AUD-P2-002：操作冲突检测不等于实际 OOXML 差异归因

- **证据位置**：现有 orchestrator 可对 intent/operation 做冲突与排序，但 package 层实际变化没有按 capability 归因。
- **影响**：共享 helper、style importer 或 finalizer 的副作用可能越过上层计划而不被发现。
- **复现**：只启用单一插件，对输出 zip parts 做 canonical diff；当前报告不能把每一处实际差异映射回 capability/operation。
- **建议边界**：执行前记录 touched target 与 precondition hash；执行后用 canonical OOXML diff 验证声明写集合；共享最终器也必须使用系统 capability ID。
- **验收用例**：每个变化均可映射到 capability、operation、target、pre/post hash 和 rollback group；未归因差异阻止发布。

### AUD-P2-003：日志与凭据安全缺少端到端验证

- **证据位置**：OpenAI-compatible Provider 有脱敏和响应大小限制，但应用、批处理、异常堆栈、审计 JSON 和 Skill/桌面端尚无统一敏感数据分类与测试。
- **影响**：正文片段、API key、URL query、模型响应或临时路径可能通过其他层进入日志。
- **复现**：在请求、异常、重试和 CLI verbose 中注入 canary secret，扫描所有日志与审计产物。
- **建议边界**：结构化日志默认只记录 hash、计数和截断后的对象 ID；敏感字段在边界统一标注与清洗；原文采样必须显式授权。
- **验收用例**：canary secret 在 stdout/stderr/log/audit/crash dump 中零出现；凭据仅通过受支持 secret source 注入。

### AUD-P2-004：真实 Word 测试覆盖不足

- **证据位置**：本次 Windows Word 标记测试仅 1 个用例；Word COM finalizer 分支覆盖率约 31%。
- **影响**：不同 Word 版本、字体、语言包、受保护视图、损坏域和清理失败无法被回归门覆盖。
- **复现**：运行 `pytest -m windows_word`，仅执行一个用例。
- **建议边界**：建立受支持 Word 版本矩阵、复杂域夹具和进程泄漏测试；CI 中至少有受控 Windows runner 的 nightly suite。
- **验收用例**：连续 10 文档、异常注入、超时、取消、崩溃恢复和多版本视觉基线全部有结果。

### AUD-P2-005：架构依赖没有自动门禁

- **证据位置**：当前源树没有生成并校验七层依赖图的 CI 规则；大文件可直接引用多层实现。
- **影响**：即使按目标架构迁移，后续修改仍可能重新引入跨层反向依赖或循环。
- **复现**：当前 CI 不能给出强连通分量和违规 import 清单。
- **建议边界**：定义包级 allowlist，CI 生成 import graph；任何上层被内核反向引用、或跨层强连通分量都失败。
- **验收用例**：注入一个 adapter -> application -> adapter 环，CI 必须稳定定位路径并失败。

### AUD-P3-001：状态、术语和文档存在多套语义

- **证据位置**：`success`、`review_required`、文件已生成、操作失败数、integrity passed 和 delivery copied 在不同入口中均可能被理解为“成功”。
- **影响**：产品、测试、Agent 和用户难以一致判断结果。
- **复现**：检查 full apply 输出和不同 CLI 的退出/复制行为。
- **建议边界**：统一状态词典、退出码和 RunResult v3；文档只使用 `passed/review_required/blocked/failed` 与独立 `deliverable`。
- **验收用例**：所有入口对同一 fixture 返回同一状态、退出码和交付资格。

## 7. 能力解耦审计

当前 19 项 refinement 插件可以被启用/停用和排序，这是“可解耦”的起点，但还不等于独立能力。按目标要求，它们共同缺少以下可证明属性：

| 属性 | 当前状态 | 目标状态 |
|---|---|---|
| 独立启用 | 有配置开关 | JobSpec 显式选择，默认 strict-selected |
| 独立测试 | 有若干插件测试 | 每包 contract + fixture + golden diff suite |
| 依赖声明 | `depends_on` | 区分 read dependency 与 write dependency |
| 写范围 | 无统一契约 | OOXML part/object/property 级 write set |
| 冲突声明 | 运行时冲突基础 | manifest 静态冲突 + plan 动态冲突 |
| 风险等级 | 无 | low/medium/high/critical，决定 gate |
| 模型依赖 | 隐式或集中 | required semantics + provider policy |
| 操作白名单 | 无 manifest 级约束 | allowed operation kinds |
| 专属验证器 | plugin validate，但不可枚举 | manifest validator IDs + required gates |
| 变更预算 | 无 | target 数、属性数、视觉区域与表示变化预算 |

因此，v1 拆分的单位不应只是“把类移动到不同文件”，而应是独立可安装、可描述、可执行、可验证的 Capability 包。

## 8. 保真与保护对象判定

### 8.1 应采用的三层不变量

1. **Authored business content**：作者输入的字符、媒体、注释内容和对象语义必须完全一致。
2. **Exact visible content**：用户在目标 Word 版本中看到的字面内容完全一致；“仅标题”“仅表格”等默认使用此模式。
3. **Authorized representation change**：编号、目录页码、域结果等只有在对应 capability 显式选择、视觉结果可接受且预算内时允许变化。

### 8.2 保护对象最小矩阵

| 对象 | 预检 | 写权限 | 后验验证 |
|---|---|---|---|
| VBA/签名 | 默认 block 或 preserve-only | v1 不写 | 部件、关系、签名状态哈希 |
| 修订 | canonical range/status 快照 | 默认不写 | author/date/type/range/text 不变 |
| 批注 | comment + range 快照 | 默认不写 | ID、范围、内容和关系不变 |
| SDT | tag/alias/binding/lock/content 快照 | manifest 明确声明 | 绑定和锁定语义不变 |
| OLE/嵌入包 | payload/relationship 快照 | v1 不写 | 字节、ProgID、关系和锚点不变 |
| 外部关系 | target/mode/source 快照 | 默认不跟随、不更新 | 清单完全一致 |
| 复杂域 | instruction/result/nesting 快照 | allowlist 逐域授权 | 逐域结果与失败原因 |
| 脚注/尾注 | ID、引用、内容快照 | 专属 capability | 双向引用、顺序和正文不变 |
| OMML 公式 | canonical XML + display/inline 位置 | 专属 capability | 数学语义、编号和锚点不变 |

## 9. Provider 与模型审计

### 9.1 保留项

- 语义 Provider 与 OOXML 写入已经有概念边界。
- 结构化请求/响应、请求哈希、覆盖率校验和文件回放适合做可重复评测。
- OpenAI-compatible 路径已有 HTTPS/loopback、响应大小、Schema 与脱敏方面的安全意识。

### 9.2 必须补齐

- `ModelPolicy`：隐私等级、允许的 Provider、固定模型版本、超时、最大重试、预算、降级和弃权。
- 一致错误模型：网络失败、Schema 失败、hash 不匹配、覆盖不全、低置信和策略拒绝必须可区分。
- 本地/离线 Provider：与云 Provider 完全同一决策契约，不引入写能力。
- 数据治理：默认不集中保存原文；只有显式授权后保存脱敏特征、标签和复核 patch。
- 模型登记簿：模型 ID 不能写成“latest”；记录 provider、model、revision、prompt/schema、评测集和阈值。

## 10. 建议的发布判定

```text
failed          任一执行错误、产物不可读或系统异常
blocked         预检/权限/保护对象/策略门拒绝，未执行或已安全回滚
review_required 产生可复核工作区，但存在 S2、弃权或非强制视觉差异
passed          所有 required gate 通过

deliverable = (status == passed)
              AND required_gates.all_passed
              AND no_unaccepted_S2
              AND artifact_hash_verified
```

S0/S1 和未接受 S2 均必须使 `deliverable=false`。任何入口都不得因为 DOCX 已生成、操作数大于零或结构完整性通过而覆盖这一判定。

## 11. 审计验收清单

- [x] 目标分支单分支克隆，HEAD/remote/branch/clean 核对。
- [x] `compileall`、pytest、分支覆盖率、`git diff --check`。
- [x] 基础、full dry-run、full apply。
- [x] 本机真实 Word COM 标记测试。
- [x] 50/100/300/1000 页性能与峰值内存。
- [x] 正式入口到发布的链路追踪。
- [x] Capability、Provider、保护对象、视觉与公开 surface 审计。
- [~] P0/P1 修复实施：状态机、初版范围门与 Web 纵向切片已完成；保护对象、Word COM、视觉和性能工作仍见迁移路线。

## 12. 最终判定

目标提交适合作为“确定性 DOCX 排版内核的原型基线”，不适合作为无需复核的一键企业交付版本。`feat/2026-09-29` 已建立首版发布状态机、人工确认、范围门和本机 Web，但可证明的保护对象不变量、真实 Word 域安全和像素视觉门仍是后续发布硬化重点。
