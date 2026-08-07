# AI Word自动精细排版项目

更新日期：2026-07-29。

# 一、源码仓库

> [Github      <-点击可在浏览器打开](https://github.com/HghG2023/wordFormatter/tree/EnterpriseProductVersionV2)

# 二、现状（13W字，250页文档测试）

## 实际结论

真实 PDR 已从正式入口完成整条链路并发布 `styled.docx`，终态为 `review_required`：

```text
S01 CLI/配置
  -> S02 输入与模板快照
  -> S03-S06 对象、顺序块、标准化与特征
  -> S07-S11 规则证据、首次决策、全文标题层级校验与复核
  -> S12-S16 DocumentTree、模板目录与 StyleBinding
  -> S17-S20 RenderTree、表格/图片增强与原位编译
  -> S21 内容/结构/媒体/关系门禁 passed
  -> S22 质量与 10 页视觉抽查
  -> S23 完整审计
  -> S24 原子发布 styled.docx（review_required）
```

4227 个渲染操作成功、0 失败；132/132 有效包部件、107/107 表格、39/39 节、68/68 图片关系和业务文本完整性均通过。386 个标题完成全文统一比较；规则模式下 130 个异常来源进入复核而未被强制升级。

## 默认增强边界

- 默认只启用表格和图片处理。
- 表格保留模板/源样式、字体、字号和列宽；只在顶部连续 1–2 行识别表头，每表集中加粗一次，重复表头、行跨页、对齐与边距采用保守默认。
- 图片保持纵横比和浮动状态；低 DPI 只提示复核。
- 标题、目录、编号、节、页眉页脚、列表、题注、公式、注释和参考文献等其他插件默认关闭，除非模板或显式配置请求。
- 不执行默认文本清理、空段删除或字符级统一格式。

## 关键问题回答

- DocumentTree 和 RenderTree 均在正式主链路中实际执行。
- 公司模板 StyleCatalog/StyleBinding 实际生成，11/11 必需角色完成绑定。
- 未知图片尺寸不会再阻断；媒体和关系保持原样。
- 源页眉页脚在未请求对应插件时保留，模板主题、字体表和页面几何仍可导入。
- 完整性门禁不是旁路报告：只有全部 blocking gate 通过才发布。
- 本次 rules-only 未调用在线 AI；AI 模式的异常标题仅降级路径已由回调 Provider 单元测试证明，但不能作为在线 Provider 可用性证明。

## 当前复核边界

- 130 个标题结构异常需要人工确认，或在提供 AI 凭据后重跑仅降级复核。
- 源文档已有 2 个断链引用，输出未新增或恶化。
- 14 个图片低于 150 DPI。
- 只检查最终输出的 10 个指定页面；未执行全 287 页、LibreOffice 或跨平台视觉验收。

# 三、详细测试报告-真实文档功能测试兼审计（2026-07-29）

## 1. 审计结论

本次审计基于分支 `feat/unified-table-formatting`、提交 `dfdc297286a25e978762c122263ad0971fd5a5de` 及其当前工作区修复。测试输入为 `PDR评审前卫星软件专项审查.docx`，模板为 `templates/enterprise-tamplate/enterprise_tamplate.docx`。

结论：**现存端到端阻断已修复，新增标题层级与表头保护后，真实 PDR 已重新生成并发布 `styled.docx`。** 正式运行状态为 `review_required`，不是 `blocked`；所有 4227 个渲染操作成功，0 个失败，内容、结构、媒体、关系和模板校验均通过。需人工复核的项目来自全局标题校验、源文档既有问题或非阻断质量提示，不代表输出损坏。

源 DOCX、公司模板和程序生成的 DOCX/PDF/JSON 产物均未被手工修改。代码、测试和说明文档是本轮唯一人工修改对象。

## 2. 输入、模板与运行结果

| 项目          | 实测值                                                       |
| ------------- | ------------------------------------------------------------ |
| Python        | `D:\Anaconda\python.exe`，Python 3.11.5                      |
| 自动测试      | `168 passed, 1 skipped in 22.21s`                            |
| 输入 SHA-256  | `C9F07E9A8E70D8046902BAED2E625CCBADDF0747F0F8B190B9912C76AD8C0213` |
| 模板 SHA-256  | `5591E2943749657129F7DB300870883BED7F9C5535EA66B9A6C06CB0C6EADB84` |
| 输入/输出结构 | 132/132 有效包部件、1626/1626 段落、107/107 表格、39/39 节、68/68 图片关系、615/615 域 |
| 正式状态      | `review_required`；`output_docx` 指向已发布的 `styled.docx`  |
| 渲染摘要      | `passed`；4227 成功操作、0 失败、0 渲染复核操作              |
| refinement    | 734 个意图、49 个 refinement 复核项                          |
| 标题全局校验  | 386 个标题；130 个异常来源进入复核                           |
| 运行时间      | DOCX 编译约 390.89 秒                                        |
| Word 导出页数 | 287 页                                                       |

正式运行目录：

`output/audit_pdr_heading_table_guard_run/PDR评审前卫星软件专项审查_20260729_191749/`

## 3. 默认细节增强政策

默认只启用 `table` 和 `image` 两类增强；标题、目录、编号、节、页眉页脚、列表、题注、公式、注释、参考文献等其他增强插件默认关闭，以公司模板和源文档为主。

表格默认配置遵循模板优先原则：

- 保留模板/源表格样式、字体、字号和既有列宽，不硬编码 `Table Grid` 或 10.5 磅字体。
- 只在表格顶部连续 1–2 行内识别表头；位置校验通过后再设置重复表头。
- 表头加粗由表格处理器集中执行一次，重复执行保持幂等；超过 48 字的表头单元格默认跳过加粗，避免重排过大。
- 行跨页策略为 `auto`：表头和短行尽量不拆分，长正文行允许跨页，避免大面积留白。
- 水平对齐为内容感知 `auto`，垂直居中；不执行文本清理或空段删除。
- 本次 107 个表格微排版操作全部成功；92 张表识别为单行表头，15 张表识别为双行表头。每张表的表头加粗 `passes = 1`，总计改动 772 个 run，0 次位置无效、0 次失败。

图片默认配置保持纵横比，最大宽度 6.0 英寸，浮动对象保持原状态；低于 150 DPI 只进入复核，不自动替换或重建媒体。无法识别尺寸的 EMF/WMF 等图片只把度量标记为未知，原媒体、关系和包部件保持不变。

## 4. 修复与回归证据

本轮修复包括：未知图片度量容错、ZIP 目录标记误判、`noBreakHyphen`/`softHyphen` 跨度映射、包/媒体完整性指纹、制表位可见文本误判、模板缺失语义样式的精确标题回退、源页眉页脚保留、字段校验基线识别、全局标题层级校验，以及表头顶部位置/单次加粗保护。

门禁结果：

- `structural_integrity_report`: `passed`，0 个问题。
- `text_fidelity_report`: `passed`。
- `cleanup_integrity_report`: `passed`，0 个清理操作。
- `micro_typography_execution_report`: `passed`，107 个表格操作。
- `content_integrity`: `passed`；业务可见文本哈希不变。
- 模板包导入保留源页眉页脚，`header_footer_policy = source_preserved`。
- 书签 249→776，新增 527 个对象身份书签，数量与计划一致。

标题识别完成后会统一比较全文大纲，检查层级跳跃、编号深度、编号句/列表误判、同级格式离群和样式层级冲突。AI 模式只把异常标题回送 Provider，并限定为“保持当前层级、降到更深层级或降为正文”，禁止升级；规则模式和外部文件模式不擅自更改，而是标记 `heading_hierarchy_review_required`。本次真实运行没有配置 AI 凭据，因此 130 个异常（112 个编号句/列表型、13 个层级跳跃、5 个格式离群）保守进入复核；AI 降级路径已由回调 Provider 单元测试验证。

## 5. 需复核但不阻断的项目

- 源文档原有 2 个断开的目录/引用目标：`_Toc4535`、`_Toc20316`。输出没有新增或恶化该问题，因此按基线降级为复核项。
- 14 个图片有效 DPI 低于 150，只提示复核；媒体哈希和关系保持一致。
- `quality_report` 汇总 382 个质量提示，0 个 blocking issue；叠加全局标题异常后 `required_review_count = 250`。
- 字段终结默认不强制刷新，本次 `field_freshness = skipped`，符合“模板/源文档优先、不额外启用其他增强”的运行政策。

## 6. 恰好 10 页视觉检查

标准 `render_docx.py` 因本机未安装 LibreOffice/soffice 无法执行；改用 Microsoft Word 只读打开最终 DOCX 并导出 PDF，再从 287 页 PDF 中只抽取 `1、6、38、55、66、82、86、139、188、256` 共 10 页检查。未对其他页面做详细视觉检查。

| 页码 | 观察                                                         |
| ---: | ------------------------------------------------------------ |
|    1 | 目录层级、点引线和页码清晰；无裁切、重叠或越界。             |
|    6 | 长表续页表头可见；边框、换行和页边距正常。                   |
|   38 | 模板重排后为正文页；段落、标题层级和留白正常。               |
|   55 | 横向密集表格完整落在页边距内；合并单元格和长文本换行稳定。   |
|   66 | 长表续页表头可见；行可在必要时跨页，无异常大片留白。         |
|   82 | 模板重排后为正文页；编号、缩进和换行无视觉破坏。             |
|   86 | 15 列宽表在横向页面内完整呈现；表题、边框、合并单元格和列内容可读。 |
|  139 | 模板重排后为正文页；公式和正文基线稳定，无裁切。             |
|  188 | 长文本表格表头可见，列宽、行高和分页稳定。                   |
|  256 | 同页多个测试用例表格边框连续，表题与正文间距正常，页底无越界。 |

抽样页未见表格越界、重叠、边框丢失或不可接受的分页碎裂。第 38、82、139 页因模板应用后分页变化而不再是原基线中的表格页，这一抽样限制已保留在结论中。

## 7. 最终判断

本轮已经证明当前代码可以在不手工修改输入、模板或输出产物的前提下，完成该复杂 PDR 的准备、语义识别、全局标题校验、模板绑定、表格/图片增强、原位编译、完整性门禁和原子发布。新旧输出均为 287 页 A4，指定 10 页抽查没有发现整体版面偏移。当前结果可用于实际状态展示；交付前仍应由文档责任人确认 130 个标题异常、2 个源引用和 14 个低 DPI 图片，或在配置 AI Provider 后重跑标题降级复核。

# 四、执行流程

# S01-S06：入口、输入和特征

## 当前状态：Verified

- S01：正式 CLI/workflow 统一成功、复核和异常终态。
- S02：输入和模板建立不可变工作副本并记录 SHA-256；原文件未修改。
- S03：对象提取保留段落、表格、节、图片和未知节点。
- S04：`document.xml` body 顺序和稳定 `SourceReference` 在真实 PDR 中完整生成。
- S05：RawDocument/schema 通过校验并写入 sidecar。
- S06：`UnrecognizedImageError` 被安全处理为未知图片度量；原媒体、关系和结构不变，完整 feature report 生成并进入 S07。

正式 PDR 的 1626 个段落、107 个表格、39 个节和 68 个图片关系均进入后续流程。ZIP 目录标记不再被误计为有效部件或媒体。

# S07-S11：Evidence、决策与复核

## S07 Evidence — Verified

`rule_evidence.generate_rule_evidence` 和 `decision_orchestrator.build_decision_request` 生成可解释证据及 canonical hash。最新 ruleset 支持中文无空格的小数标题和图/表题模式。

## S08 Rules — Verified

`RuleOnlyDecisionProvider.decide` 已接入正式 provider 选择。本次 PDR 以 rules-only 实际执行，识别摘要覆盖文档标题、5 级标题、图/表题、正文、表格和 passthrough 对象。

## S09 AI — Implemented（本次未选择）

OpenAI、DashScope 和 OpenAI-compatible Provider 及 Composite 回退有契约测试。首次识别后，只把全文校验发现的异常标题送入 `downgrade_only` 第二次复核；允许保持、降到更深层级或降为正文，禁止升级。当前任务没有网络调用或 AI 结果；该路径已由回调 Provider 单元测试覆盖，Agent Skill 契约仍未注册 CLI。

## S10 Resolver — Verified

`heading_hierarchy` 先统一比较全文 386 个标题的层级跳跃、编号深度、列表形态、同级格式和样式冲突，再由 `resolve_decisions` 执行对象硬约束、标题唯一性和正文保护。规则模式不会把已标记异常的标题再次确定性升级。本次真实 PDR 已产生 `heading_hierarchy_report.json` 和 `resolved_decisions.json` 并进入 DocumentTree。

## S11 人工复核 — Implemented

正式 PDR 已生成 JSON/HTML 复核数据。最终有 250 个 required review，其中包括 130 个标题结构异常（112 个列表型、13 个跳级、5 个格式离群），源断链引用和低 DPI 图片也均可定位；当前仍缺少人工决定写回和回放 UI。

下一状态条件：为人工/AI 标题降级决定增加签署、写回和回放能力，并继续扩充关键标题、图题、表题和宽表基线。

# S12-S17：语义树、模板和操作图

## S12/S13 DocumentTree — Verified

`build_document_tree` 只消费 resolved decisions，`validate_document_tree` 检查版本、层级、ID 和来源。正式 Renderer 不重新识别语义。本次 PDR 已生成并校验 `tree.json`。

## S14 模板解析 — Verified

公司模板已通过输入检查并快照，SHA-256 为 `5591E...ADB84`。`load_template_bundle`、`build_style_catalog` 和 validator 在正式 PDR 中完成，模板校验为 `valid`。

## S15 样式候选 — Verified

StyleCatalog、AnchorDetector 和样式/编号依赖导入读取真实 DOCX 定义，不靠视觉相近猜测。实际 PDR 的 11 个必需样式角色均完成映射。

## S16 StyleBinding — Verified

`StyleBindingResolver` 要求唯一 `style_id + style_name + style_type + template_hash`；缺失或冲突在 strict 模式阻断。本次已生成 `style_bindings.json`，11/11 必需角色完成绑定。

## S17 RenderTree + refinement — Verified

基础 RenderTree 由树/绑定驱动，`RefinementOrchestrator` 生成计划，`RefinementPlanCompiler` 将其合入同一操作图。本次默认只启用表格/图片，生成 734 个 refinement 意图；4227 个渲染操作全部成功，同段跨度未再假阻断。

下一状态条件：增加同一输入连续两次运行的幂等性验收和更多模板切换回归。

# S18-S24：渲染、门禁与发布

## S18 事务渲染 — Verified

`DocxInPlaceCompiler`、SourceLocator 和注册处理器在临时副本执行。正式 PDR 的 4227 个操作全部成功，0 失败；`noBreakHyphen`/`softHyphen` 和同段跨度前置条件未再产生假阻断。

## S19 图、表、题注 — Verified

真实 107 个表格全部应用模板优先配置；图片保持媒体、关系、纵横比和浮动状态。表格不默认覆盖模板样式、字体、字号或列宽，也不执行文本清理。表头只允许位于顶部连续 1–2 行，并由表格处理器统一加粗一次：92 个单行、15 个双行表头，107 次 `passes=1`，0 次位置无效或失败。

## S20 文档级布局 — Verified / 有限范围

公司模板样式、主题、字体表和页面几何导入；未请求页眉页脚插件时保留源页眉页脚。字段默认不刷新。Word 只读导出最终输出为 287 页。

## S21 完整性门禁 — Verified

132/132 有效包部件、1626/1626 段落、107/107 表格、39/39 节和 68/68 图片关系保持一致；业务文本哈希不变，结构完整性 0 问题。

## S22 质量与视觉 — Verified / review_required

质量报告 0 个 blocking issue。130 个标题结构异常、2 个源断链引用和 14 个低 DPI 图片进入复核。10 页最终输出抽查未见表格越界、重叠、边框丢失或不可接受分页碎裂；新旧结果均为 287 页 A4。

## S23 审计 — Verified

v3 `audit_log.json`、v2 `run_result.json`、`heading_hierarchy_report.json` 和完整 artifact map 均生成，终态明确为 `review_required`。

## S24 发布 — Verified

全部 blocking gate 通过后原子发布 `styled.docx`。源 DOCX、模板和程序输出没有被手工修改。
