# Word 文档结构识别与自动排版引擎企业级产品补充调整报告

> 历史需求盘点：本文保留早期产品化 TODO，不再作为当前完成度来源。2026-07-29 当前状态、真实 PDR 阻断和下一步优先级以 `docs/current_code_audit.md`、`docs/development_roadmap.md` 和 `docs/project_flow/` 为准。

> 适用对象：项目负责人、开发团队、信息化部门、测试团队、未来产品化/交付团队。  
> 报告目的：基于当前代码层面状态，完整列明从“已有工程闭环”走向“企业级产品”仍需补充、调整、加固和验收的全部关键内容。  
> 展开方式：不按阶段拆分，按企业级产品所需能力域进行归纳。

---

## 1. 当前项目状态判断

当前项目已经形成较清晰的工程主线：输入文档被抽取为 `RawDocument`，经结构识别形成 `Recognition`，再构建为 `DocumentTree`，进一步生成 `RenderTree`，最后由 Word 渲染器执行并输出 `styled.docx`、中间 JSON 产物和质量报告。

这说明项目已经完成了从“直接操作 Word 格式”到“结构事实驱动排版”的核心架构转型，具备继续产品化的基础。

当前项目已经具备的能力包括：

- DOCX、TXT、Markdown、OCR JSON、PDF 等输入适配入口。
- DOCX 段落、表格、图片关系、样式、位置和元数据抽取。
- 标题、正文、图题、表题、公式题注、目录、摘要、参考文献、附录、致谢等基础语义识别。
- DocumentTree 构建、标题层级修复、题注绑定、审计日志记录。
- 模板包加载、JSON profile 加载、模板仓库 UID 复用、样式锚点扫描与缓存。
- RenderTree 构建、编号生成、样式匹配、布局操作生成。
- Word 渲染的 `inplace` 与 `rebuild` 两种模式。
- 基础渲染操作执行，包括文本设置、段落样式应用、清除直接格式、标题同页控制、分页控制、图片居中、表格样式应用等。
- 质量检查体系，包括树校验、渲染树校验、模板样式缺失、低置信度识别、未绑定题注、渲染失败和 unsupported 操作。
- 单文件处理、批处理、模板构建命令、中间产物保存和质量报告输出。

但从企业级产品要求看，当前项目仍处于“主流程可运行、架构已成型、关键能力待加固”的状态。主要短板集中在以下方面：

- 新旧两套流水线并存，主线边界需要收敛。
- 中文规则存在编码异常风险。
- 模板样式复制还需要高保真验证。
- Word 高级对象能力不足。
- `source_ref` 对复杂 DOCX 对象的定位能力不足。
- PDF 能力仍偏接口或占位。
- 批量处理、性能、异常恢复和可观测性不足。
- 人工复核、交付管理、权限、配置、文档和测试体系还未达到企业产品标准。

---

## 2. 企业级产品目标定义

企业级产品不能只定义为“可以生成一个 Word 文件”，而应定义为：

> 面向真实企业文档场景，能够稳定接收多种来源文档，抽取结构事实，识别语义层级，匹配企业模板，执行高保真 Word 排版，输出可审计结果，并支持批量处理、人工复核、异常恢复、模板管理、质量追踪和可持续维护的文档自动排版系统。

企业级产品的核心要求包括：

1. **结果稳定**：同一输入、同一模板、同一配置下，多次运行结果一致。
2. **内容安全**：不得修改正文内容，所有文本改写必须可追踪、可关闭、可审计。
3. **格式高保真**：尽量复制模板中的样式定义，而不是在代码中手写字体、字号、行距等细节。
4. **结构可解释**：每个输出格式都能追溯到输入来源、识别结果、树节点和渲染操作。
5. **失败可定位**：任何失败都不能只给出笼统报错，必须定位到文件、节点、source_ref、操作、模板样式和建议动作。
6. **批量可控**：支持多文件、多模板、多任务、失败重试、任务汇总和交付目录管理。
7. **人工可复核**：低置信度识别、样式缺失、题注未绑定、unsupported 操作必须能被人工查看和修正。
8. **模板可治理**：模板能够扫描、建档、校验、版本化、复用、废弃和回滚。
9. **工程可维护**：主入口清晰、模块边界清晰、测试覆盖充分、日志审计完整、部署方式标准化。
10. **风险可控制**：对 PDF、复杂公式、复杂交叉引用等高风险能力有清晰边界，不能静默失败。

---

## 3. 产品边界与能力定位需要调整

### 3.1 明确主产品能力

当前项目应将主产品能力定义为：

```text
DOCX 文档结构识别 + 企业模板匹配 + Word 高保真自动排版 + 质量报告 + 人工复核
```

需要避免把当前产品定义过宽，尤其不能把 PDF 高保真解析、多格式完美还原、复杂 Word 域完全自动化作为近期核心卖点。

企业级产品的优先能力边界应为：

- 主输入：`.docx`
- 主输出：`.docx`
- 主流程：结构识别、模板匹配、排版渲染、质量检查
- 主要对象：标题、正文、编号、图、图题、表、表题、公式题注、目录占位、页眉页脚、参考文献、附录
- 主模式：原文档 `inplace` 排版优先，`rebuild` 作为结构化重建或非 DOCX 输入的补充

### 3.2 明确非核心或高风险能力边界

以下能力需要在产品中明确标记为“增强能力”或“受限能力”，不能默认承诺完全可靠：

- PDF 高保真结构还原。
- 扫描 PDF 版面还原。
- 复杂 Word 域更新。
- REF/PAGEREF 交叉引用自动维护。
- MathType、OMML、嵌入式 OLE 公式高保真处理。
- 文本框、形状、SmartArt、复杂浮动对象。
- 多栏、脚注、尾注、批注、修订痕迹。
- 超复杂合并单元格表格重排。

这些能力不是不能做，而是必须纳入明确的 unsupported/report/review 体系，不能静默跳过。

---

## 4. 工程主线需要收敛

### 4.1 确立唯一主入口（已经明确唯一主线）

当前项目存在两条实现线：

```text
当前主实现：src/document_engine
历史兼容实现：main.py + FileProcess + StructuralAnalysis + RenderProcess + FormatProcess + QualityProcess
```

企业级产品必须明确：

```text
src/document_engine 是唯一主线工程。
根目录 main.py 与旧目录全部标记为 legacy。
```

需要补充调整：

- 在 README、开发文档、命令行帮助中明确唯一推荐入口。
- 新功能只能进入 `src/document_engine`。
- 旧模块只能作为兼容层、迁移来源或 fallback，不再作为主流程扩展点。
- 对旧模块建立 `legacy_adapter` 或 `compat` 边界，不允许新代码直接散落调用旧目录。
- 梳理旧模块中仍有价值的能力，迁移到新版模块，例如：
  - `FormatProcess.DocumentPostProcessor` 的表格后处理。
  - `StyleApplier` 的模板样式复制经验。
  - 旧版 Word COM/PDF 转换能力。
  - 旧版质量报告中的成熟检查项。

### 4.2 统一数据模型

企业级产品必须避免同一概念存在多套模型。

需要统一以下对象：

| 概念 | 当前风险 | 调整要求 |
|---|---|---|
| RawDocument | 新旧抽取模型并存 | 统一以 `src/document_engine/raw` 为标准 |
| RecognitionResult | 新旧识别结果结构不同 | 统一字段、置信度、候选类型和审计格式 |
| DocumentTree | 新旧树模型重复 | 保留一个权威结构模型 |
| RenderTree | 新旧渲染计划重复 | 统一操作定义、节点定义和状态定义 |
| QualityReport | 新旧质量报告口径不同 | 统一 issue id、severity、blocking、metrics |
| TemplateProfile | 旧 styles.json 与新 profile 共存 | 建立标准 schema 和 legacy 转换层 |

### 4.3 建立模块依赖规则

需要明确依赖方向：

```text
input/raw -> recognition -> tree -> render_tree -> renderer -> quality
                 template -> render_tree
                 template_style -> template
                 numbering/caption/reference/layout -> render_tree
```

不允许出现：

- renderer 反向修改 DocumentTree。
- quality 内部重新识别文档。
- recognition 直接依赖 renderer。
- legacy 模块反向调用主包内部对象。
- 模板模块直接写死具体业务文档格式。

---

## 5. 输入抽取能力需要补齐

### 5.1 DOCX 抽取需要从轻量抽取升级为结构事实抽取

当前 DOCX 抽取已经能读取段落、表格、图片关系、样式和部分元数据，但企业级产品需要更完整的 DOCX 事实层。

需要补充：

- 段落完整 run 信息：
  - run 文本；
  - run 样式；
  - 加粗、斜体、下划线；
  - 字体、字号；
  - 上标、下标；
  - 超链接；
  - 域代码；
  - 内嵌图片；
  - 内嵌公式；
  - 修订痕迹。

- 段落完整格式信息：
  - 段落样式名；
  - 样式 ID；
  - 继承样式；
  - 对齐方式；
  - 左右缩进；
  - 首行缩进；
  - 段前段后；
  - 行距；
  - 大纲级别；
  - 是否分页前；
  - 是否与下段同页；
  - 是否孤行控制。

- 表格完整结构：
  - 表格索引；
  - 行列数；
  - 单元格文本；
  - 合并单元格；
  - 表格样式；
  - 表格宽度；
  - 单元格宽度；
  - 单元格边距；
  - 边框；
  - 底纹；
  - 表头行；
  - 表格标题绑定关系；
  - 表格所在段落位置。

- 图片完整结构：
  - 图片 relationship id；
  - 图片文件名；
  - 图片二进制 hash；
  - 原始宽高；
  - 显示宽高；
  - inline / floating 类型；
  - 所在段落；
  - 前后文本上下文；
  - 图片题注绑定关系。

- 公式完整结构：
  - OMML 公式；
  - MathType / OLE 公式占位；
  - 公式所在段落；
  - 公式编号；
  - 公式题注。

- 页面与节信息：
  - section 数量；
  - 页边距；
  - 纸张大小；
  - 横向/纵向；
  - 页眉页脚；
  - 首页不同；
  - 奇偶页不同；
  - 分节符位置。

### 5.2 source_ref 体系需要增强

当前 `source_ref` 主要是 `paragraph:index`、`table:index` 这类简单定位。企业级产品需要稳定、可审计、可回放的定位系统。

需要补充：

```text
paragraph:12
paragraph:12/run:3
paragraph:12/drawing:0
paragraph:12/field:1
table:2
table:2/row:3/cell:4
table:2/row:3/cell:4/paragraph:0
section:1/header:default/paragraph:2
section:1/footer:first/paragraph:1
footnote:4/paragraph:0
textbox:3/paragraph:2
```

每个 `source_ref` 应该满足：

- 能从 RawDocument 追踪到原始 Word 对象。
- 能从 DocumentTree 追踪到 RecognitionResult。
- 能从 RenderTree 追踪到 RenderOperation。
- 能从 quality_report 定位到问题对象。
- 能在人工复核 HTML 中显示原文上下文。

### 5.3 输入文件完整性检查

需要增加输入前置检查：

- 文件是否存在。
- 文件是否可读。
- 文件后缀是否支持。
- DOCX 是否损坏。
- 是否加密。
- 是否包含宏。
- 是否处于只读/锁定状态。
- 是否存在过大图片。
- 是否存在异常嵌入对象。
- 是否包含修订痕迹或批注。
- 是否超过配置的最大页数、最大字符数、最大图片数、最大表格数。

检查结果应写入：

```text
input_precheck.json
quality_report.json
run_result.json
```

---

## 6. 中文规则和语义识别需要加固

### 6.1 修复中文编码问题

当前代码中存在中文字符串乱码风险，例如图题、表题、中文编号、默认编号格式等。企业级产品必须消除该风险。

需要调整：

- 全部源码统一 UTF-8。
- 所有中文正则单独集中到规则文件或常量文件。
- 增加编码扫描脚本，检测 `鍥`、`琛` 等异常字符。
- 对中文规则建立单元测试。
- 对中文样本文档建立回归测试。

必须覆盖：

- `摘要`
- `目录`
- `引言`
- `正文`
- `结论`
- `参考文献`
- `附录`
- `致谢`
- `图1`
- `图 1`
- `图1-1`
- `图 1.1`
- `表1`
- `表 1`
- `表1-1`
- `公式（1）`
- `式（1-1）`
- `一、`
- `（一）`
- `1.`
- `1.1`
- `1.1.1`
- `第1章`
- `第一章`

### 6.2 建立规则识别配置化机制

当前规则主要在代码中。企业级产品需要支持规则配置化。

需要补充：

```text
recognition_rules/
  zh_common.yaml
  academic_report.yaml
  government_report.yaml
  bid_document.yaml
  enterprise_standard.yaml
```

规则内容包括：

- 标题模式。
- 图题模式。
- 表题模式。
- 公式题注模式。
- 特殊章节模式。
- 参考文献模式。
- 附录模式。
- 忽略规则。
- 高风险误判规则。
- 置信度权重。

### 6.3 识别结果需要可解释

每个识别结果不能只保存最终类型，还应保存：

- 命中的规则 ID。
- 命中的正则表达式。
- 命中的文本片段。
- 规则置信度。
- AI 置信度。
- 最终决策理由。
- 是否需要人工复核。
- 与上下文的关系判断。

建议 RecognitionResult 增强为：

```json
{
  "source_ref": "paragraph:12",
  "text": "1.1 研究背景",
  "rule_candidates": [
    {
      "type": "heading",
      "level": 2,
      "confidence": 0.92,
      "rule_id": "zh_numbered_heading_dot_level_2",
      "matched_text": "1.1"
    }
  ],
  "ai_candidates": [],
  "final_candidate": {
    "type": "heading",
    "level": 2,
    "confidence": 0.92,
    "reason": "matched numbered heading rule"
  },
  "review_required": false
}
```

### 6.4 AI 兜底识别需要可控

当前默认识别模式可能依赖 AI。企业级产品中 AI 必须是可控增强项，而不是不可控主依赖。

需要补充：

- `rules`、`ai_rules`、`ai_only` 三种模式清晰定义。
- 无 API key 时自动降级为 rules，并写入 warning。
- AI 调用超时、失败、限流、响应异常时不能导致整份文档直接失败。
- AI 结果必须有 schema 校验。
- AI 只允许修改“结构标签”，不得改正文内容。
- AI 调用内容需要脱敏选项。
- AI 结果需要缓存，避免重复调用。
- AI 结果需要记录 prompt_version、model、timestamp、hash。

---

## 7. DocumentTree 需要强化为企业级结构事实层

### 7.1 树模型字段需要补齐

当前 DocumentNode 已有 `node_id`、`node_type`、`parent_id`、`children`、`source_refs`、`text`、`confidence`、`provenance`、`metadata`。企业级产品需要进一步标准化。

建议 DocumentNode 必备字段：

```json
{
  "node_id": "node_001",
  "node_type": "heading",
  "semantic_type": "chapter_heading",
  "level": 1,
  "parent_id": "root",
  "children": [],
  "source_refs": ["paragraph:0"],
  "text": "第一章 项目概述",
  "normalized_text": "项目概述",
  "confidence": 0.98,
  "provenance": {
    "recognition_id": "rec_001",
    "detector": "rule",
    "rule_id": "zh_chapter_heading"
  },
  "metadata": {
    "original_style_name": "标题 1",
    "original_outline_level": 1,
    "caption_target_node_id": null,
    "numbering_required": true,
    "review_required": false
  }
}
```

### 7.2 标题层级修复需要可审计

当前已能自动修复标题跳级，但企业级产品不能只修复不记录。

需要明确记录：

- 原始识别层级。
- 修复后层级。
- 修复原因。
- 影响的节点。
- 是否需要人工确认。

例如：

```json
{
  "event": "heading_level_repaired",
  "node_id": "node_024",
  "original_level": 3,
  "repaired_level": 2,
  "reason": "heading jumped from level 1 to level 3",
  "review_required": true
}
```

### 7.3 内容挂载规则需要完整

需要建立明确的挂载规则：

- 文档根节点下允许出现哪些节点。
- 标题节点下允许出现哪些子节点。
- 正文是否允许作为根节点直接子节点。
- 图、表、公式如何挂载到最近标题。
- 题注如何向前或向后绑定对象。
- 摘要、目录、参考文献、附录是否作为 section。
- 连续题注、缺失对象、对象缺失题注如何处理。

### 7.4 树校验规则需要增强

需要增加：

- 根节点唯一性。
- 节点 ID 唯一性。
- parent-child 双向一致性。
- source_ref 存在性。
- 标题层级合法性。
- 题注绑定合法性。
- 图表公式与题注关系完整性。
- 重复标题检测。
- 空标题检测。
- 异常短标题检测。
- 疑似正文误判为标题检测。
- 章节编号连续性检测。

---

## 8. RenderTree 需要强化为企业级执行计划层

### 8.1 RenderTree 应成为唯一渲染契约

企业级产品中 renderer 不应自行判断文档结构，而应只执行 RenderTree。

RenderTree 必须包含：

- 渲染节点。
- 样式映射。
- 编号结果。
- 显示文本。
- 布局要求。
- 操作序列。
- 执行前置条件。
- 失败策略。
- fallback 策略。
- 是否允许修改正文。
- 是否允许覆盖原样式。

### 8.2 RenderOperation 需要标准化

当前已有部分 operation，但需要建立完整操作规范。

建议分为：

#### 文本类操作

- `set_text`
- `preserve_text`
- `normalize_whitespace`
- `set_caption_text`
- `insert_number_prefix`
- `remove_existing_number_prefix`

#### 段落样式类操作

- `apply_paragraph_style`
- `apply_character_style`
- `clear_direct_formatting`
- `preserve_direct_formatting`
- `set_alignment`
- `set_indent`
- `set_spacing`
- `set_line_spacing`
- `set_outline_level`

#### 编号类操作

- `set_heading_numbering`
- `set_caption_numbering`
- `set_list_numbering`
- `clear_list_numbering`

#### 表格类操作

- `apply_table_style`
- `set_table_width`
- `set_table_alignment`
- `set_cell_margin`
- `set_cell_border`
- `set_repeat_table_header`
- `set_row_height`
- `set_column_width`
- `fit_table_to_page`

#### 图片类操作

- `center_image`
- `resize_image`
- `set_image_inline`
- `set_image_wrap`
- `fit_image_to_page_width`
- `preserve_image_ratio`

#### 页面类操作

- `set_page_break_before`
- `set_keep_with_next`
- `set_keep_together`
- `set_widow_control`
- `insert_section_break`
- `set_page_margins`

#### 文档级操作

- `insert_toc`
- `update_toc_placeholder`
- `insert_header`
- `insert_footer`
- `insert_page_number`
- `update_fields`

每个 operation 必须具备统一字段：

```json
{
  "operation_id": "op_001",
  "operation": "apply_paragraph_style",
  "node_id": "node_012",
  "source_refs": ["paragraph:12"],
  "target_type": "paragraph",
  "value": "标题 1",
  "preconditions": ["style_exists"],
  "on_failure": "report_and_continue",
  "blocking": false,
  "fallback": ["标题 1", "Heading 1"],
  "audit_required": true
}
```

### 8.3 RenderTree 校验需要增强

需要检查：

- 每个 RenderNode 是否有对应 DocumentNode。
- 每个 operation 是否有合法 source_ref。
- 每个 style 是否存在于模板锚点或目标文档样式库。
- 每个编号是否唯一、连续、符合模板格式。
- 每个题注是否有目标对象。
- 每个图片 resize 是否有尺寸信息。
- 每个表格操作是否有 table source_ref。
- unsupported 操作是否进入质量报告。
- blocking 操作失败是否阻断交付。

---

## 9. 模板系统需要升级为模板治理体系

### 9.1 模板包结构需要标准化

当前模板包支持 `template.docx` / `tamplate.docx`、`styles.json`、`reflection.json`、`template_profile.json`。企业级产品需要统一模板包规范。

建议标准模板包：

```text
template_package/
  template.docx
  template_profile.json
  style_anchors.json
  anchor_hints.json
  validation_report.json
  scan_summary.json
  sample_input.docx
  sample_expected.docx
  README.md
```

其中：

- `template.docx`：真实企业模板。
- `template_profile.json`：模板逻辑配置。
- `style_anchors.json`：语义 ID 到真实 Word 样式名的映射。
- `anchor_hints.json`：人工指定锚点提示。
- `validation_report.json`：模板校验结果。
- `scan_summary.json`：模板扫描摘要。
- `sample_input.docx`：模板测试输入。
- `sample_expected.docx`：模板预期效果参考。
- `README.md`：模板用途、适用范围、维护人、版本说明。

### 9.2 语义样式契约需要标准化

企业级产品中，所有模板都应遵循统一 semantic id 契约。

建议基础 semantic id：

```text
heading.level_1
heading.level_2
heading.level_3
heading.level_4
heading.level_5
heading.level_6
paragraph.normal
paragraph.body
paragraph.quote
paragraph.note
caption.figure
caption.table
caption.formula
table.normal
table.grid
figure.normal
formula.normal
toc.title
toc.entry
abstract.title
abstract.body
references.title
references.item
appendix.title
appendix.body
header.default
footer.default
```

每个 semantic id 应定义：

- 是否必需。
- 适用节点类型。
- 可接受的 Word 样式类型。
- 是否允许多个候选样式。
- fallback 顺序。
- 缺失时是否阻塞。

### 9.3 样式锚点检测需要更可靠

当前锚点检测包括 marker、锚点表、hint、规则推断。企业级产品需要明确优先级：

```text
人工显式 anchor_hints > 模板内锚点表 > 样例文本 marker > 规则推断 > 默认 fallback
```

必须补充：

- 多候选样式排序。
- 置信度计算。
- 样式名冲突处理。
- 样式 ID 与样式名双重验证。
- 段落样式、字符样式、表格样式区分。
- 样式存在但未使用的检测。
- 样式使用了但未定义的检测。
- 模板被修改后的 hash 变更检测。

### 9.4 模板仓库需要具备管理能力

当前已有 `TemplateRepository`，但企业级产品还需要：

- 模板注册。
- 模板列表查看。
- 模板详情查看。
- 模板校验。
- 模板重新扫描。
- 模板版本管理。
- 模板废弃。
- 模板回滚。
- 模板适用范围标记。
- 模板使用次数统计。
- 模板最近使用时间。
- 模板质量评分。
- 模板缺失锚点报告。

建议增加 CLI：

```powershell
python -m document_engine.cli.main template list
python -m document_engine.cli.main template show tpl_xxx
python -m document_engine.cli.main template validate tpl_xxx
python -m document_engine.cli.main template rebuild tpl_xxx --force
python -m document_engine.cli.main template remove tpl_xxx
python -m document_engine.cli.main template export tpl_xxx --output package.zip
```

### 9.5 模板样式复制需要高保真

这是产品成败的核心。

需要确保复制的不只是样式名，而是完整样式定义，包括：

- `styles.xml`
- `numbering.xml`
- `theme.xml`
- `fontTable.xml`
- 样式依赖关系。
- baseOn 样式。
- next 样式。
- linked 样式。
- 段落样式。
- 字符样式。
- 表格样式。
- 编号样式。
- 主题字体。
- 中文字体。
- 英文字体。

必须处理：

- 目标文档已有同名样式但定义不同。
- 模板样式依赖其他样式。
- 编号样式与段落样式绑定。
- 表格样式依赖主题。
- 样式 ID 冲突。
- 样式名冲突。
- 中文样式名与英文样式名兼容。

质量报告中必须给出：

```json
{
  "style_copy": {
    "status": "success|partial|failed",
    "copied_styles": [],
    "skipped_styles": [],
    "conflicted_styles": [],
    "missing_dependencies": [],
    "numbering_copied": true,
    "theme_copied": true
  }
}
```

---

## 10. Word 渲染能力需要补齐

### 10.1 渲染后端需要分层

单纯依赖 `python-docx` 不足以覆盖企业级 Word 高级能力。建议渲染后端分为三层：

```text
Renderer API
  -> python-docx backend：基础段落、表格、样式操作
  -> OOXML backend：直接修改 Word XML，处理 python-docx 不支持能力
  -> Word COM backend：Windows 环境下更新目录、域、PDF 导出等
```

每个后端必须声明：

- 支持的 operation。
- 不支持的 operation。
- 失败行为。
- 平台要求。
- 是否可用于服务端。
- 是否可用于批处理。

### 10.2 inplace 渲染需要增强

`inplace` 是最符合“不修改内容，只套格式”的模式，但需要增强：

- 更稳定的 source_ref 到 Word 对象定位。
- 支持段落内 run 保留。
- 支持只改段落样式不改文本。
- 支持题注编号改写时保留题注正文。
- 支持清除直接格式的可配置策略。
- 支持样式应用失败 fallback。
- 支持渲染前备份。
- 支持渲染后 diff 检查。

### 10.3 rebuild 渲染需要定位为补充能力

`rebuild` 适合非 DOCX 输入和结构化重建，但它容易丢失原文档复杂对象。需要明确：

- rebuild 不作为默认高保真模式。
- rebuild 必须在报告中提示可能丢失复杂格式。
- rebuild 应保留文本、表格、图片的最小可用结构。
- rebuild 不应静默丢弃图片、公式、表格。
- rebuild 需要输出丢失对象清单。

### 10.4 标题渲染能力

需要支持：

- 标题样式应用。
- 标题编号插入。
- 标题原编号识别与清理。
- 标题跳级修复后的编号重算。
- 标题大纲级别设置。
- 标题分页前设置。
- 标题与后文同页。
- 六级标题完整支持。
- 中文编号格式支持，如“一、”“（一）”“第一章”。

### 10.5 正文渲染能力

需要支持：

- 正文样式应用。
- 保留原文 run。
- 可配置是否清除直接格式。
- 保留超链接。
- 保留脚注引用。
- 保留上标下标。
- 保留特殊字符。
- 段前段后、行距、缩进应用。
- 段落级 direct formatting 冲突报告。

### 10.6 图与图题渲染能力

需要支持：

- 图片居中。
- 图片按页面宽度缩放。
- 保持纵横比。
- 图片与图题同页。
- 图题样式应用。
- 图题自动编号。
- 图题位置校验。
- 图题缺失检测。
- 图片缺失图题检测。
- 图片过大、过小、低清晰度检测。
- 浮动图片 fallback 为 inline 的策略。

### 10.7 表格与表题渲染能力

需要支持：

- 表格样式应用。
- 表格居中。
- 表格宽度适配页面。
- 表格列宽调整。
- 表格行高调整。
- 表格表头行重复。
- 单元格边距设置。
- 表格边框设置。
- 表格跨页控制。
- 表题样式应用。
- 表题自动编号。
- 表题与表格同页。
- 复杂合并单元格保护。
- 表格过宽检测。
- 表格空行空列检测。

### 10.8 公式与公式题注能力

需要支持：

- 公式对象识别。
- 公式题注识别。
- 公式编号生成。
- 公式居中。
- 公式编号右对齐。
- OMML 公式保留。
- OLE/MathType 公式标记为受限对象。
- 公式无法处理时报告 review_required。

### 10.9 目录能力

企业级产品至少需要两种目录策略：

1. 占位策略：识别已有目录区域，不破坏，不强制更新。
2. 自动策略：插入或更新 Word TOC 字段。

需要支持：

- 目录标题样式。
- 目录条目样式。
- 根据标题大纲级别生成目录。
- Word COM 环境下更新目录域。
- 非 COM 环境下提示用户打开 Word 后更新域。
- 目录更新失败进入质量报告。

### 10.10 页眉页脚能力

需要支持：

- 默认页眉。
- 默认页脚。
- 首页不同。
- 奇偶页不同。
- 页码插入。
- 公司名称、报告名称、密级、版本号等变量替换。
- 页眉页脚模板样式复制。
- 分节文档页眉页脚处理。

---

## 11. 编号、题注和引用能力需要增强

### 11.1 编号规则配置化

需要支持不同编号体系：

```text
1 / 1.1 / 1.1.1
一、 / （一） / 1.
第1章 / 1.1 / 1.1.1
图 1-1
表 1-1
公式（1-1）
```

编号配置应进入模板 profile：

```json
{
  "numbering": {
    "heading": {
      "level_1": "第{n}章",
      "level_2": "{parent}.{n}",
      "level_3": "{parent}.{n}"
    },
    "figure": "图 {chapter}-{n}",
    "table": "表 {chapter}-{n}",
    "formula": "（{chapter}-{n}）"
  }
}
```

### 11.2 已有编号清理

自动编号前必须识别并可配置处理已有编号：

- 保留已有编号。
- 删除已有编号并重排。
- 只在缺失编号时补充。
- 编号冲突进入复核。

### 11.3 题注绑定需要更可靠

需要支持：

- 图在前、题注在后。
- 题注在前、表在后。
- 连续多图多题注。
- 一图多子图。
- 一表多段题注。
- 题注与对象跨页。
- 题注缺失。
- 对象缺失题注。

每个题注绑定结果应包含：

```json
{
  "caption_node_id": "node_033",
  "target_node_id": "node_032",
  "caption_type": "figure",
  "direction": "previous",
  "distance": 1,
  "confidence": 0.94,
  "review_required": false
}
```

### 11.4 引用检测需要增强

当前引用检测主要是正则。企业级产品需要支持：

- “见图1-1”。
- “如表2-3所示”。
- “公式（3-1）”。
- “第2章”。
- “见附录A”。
- REF/PAGEREF 域识别。
- 引用目标存在性检查。
- 引用编号更新后的同步检查。

对于不能自动修复的引用，应进入质量报告。

---

## 12. 质量检查体系需要升级

### 12.1 质量报告应成为交付门禁

企业级产品必须明确：

```text
styled.docx 不是唯一交付结果。
quality_report.json/html 是交付可信度证明。
```

质量状态建议统一为：

```text
passed：可直接交付
review_required：可生成结果，但必须人工复核
blocked：结果不可交付
failed：流程异常失败
```

### 12.2 Issue 分类需要标准化

建议 issue 分类：

| 类别 | 示例 |
|---|---|
| input | 文件损坏、格式不支持、文档过大 |
| recognition | 低置信度、标题误判、题注识别失败 |
| tree | 标题跳级、节点挂载异常、题注未绑定 |
| template | 样式锚点缺失、模板校验失败、样式冲突 |
| render | 操作失败、source_ref 失效、unsupported 操作 |
| output | DOCX 保存失败、文件无法打开、样式未生效 |
| performance | 处理超时、内存占用过高 |
| security | 宏、加密、敏感信息、路径风险 |

### 12.3 Issue 字段需要完整

每个 issue 应包含：

```json
{
  "issue_id": "ISSUE_RENDER_STYLE_MISSING_001",
  "category": "template",
  "severity": "error",
  "blocking": true,
  "node_id": "node_012",
  "source_refs": ["paragraph:12"],
  "operation_id": "op_045",
  "message": "模板中缺少 heading.level_2 对应样式",
  "suggestion": "在模板中添加二级标题锚点，或在 anchor_hints.json 中指定样式名",
  "metadata": {
    "semantic_id": "heading.level_2",
    "template_uid": "tpl_xxx"
  }
}
```

### 12.4 质量指标需要量化

建议输出 metrics：

```json
{
  "metrics": {
    "paragraph_count": 120,
    "table_count": 8,
    "figure_count": 12,
    "heading_count": 34,
    "recognition_avg_confidence": 0.91,
    "low_confidence_count": 3,
    "style_apply_success_rate": 0.98,
    "render_operation_success_rate": 0.96,
    "unsupported_operation_count": 2,
    "unbound_caption_count": 1,
    "processing_seconds": 18.3,
    "peak_memory_mb": 512
  }
}
```

### 12.5 HTML 报告需要可复核

当前 HTML 报告需要增强为人工复核页面，至少包含：

- 文档基本信息。
- 模板信息。
- 总体质量状态。
- 阻塞问题列表。
- 需要复核问题列表。
- 每个问题的原文上下文。
- source_ref 定位。
- node_id 定位。
- operation_id 定位。
- 建议修复动作。
- 中间产物链接。
- styled.docx 链接。
- render_report 链接。

---

## 13. 人工复核与修正机制需要补充

企业级产品不能假设所有识别和排版都完全自动正确，必须提供人工复核闭环。

需要补充：

### 13.1 复核数据包

每次运行输出：

```text
review_package/
  review.html
  review_items.json
  raw_document.json
  recognize.json
  tree.json
  render.json
  styled.docx
```

### 13.2 复核项类型

包括：

- 低置信度标题。
- 疑似正文误判标题。
- 疑似标题误判正文。
- 未绑定题注。
- 样式缺失。
- unsupported 操作。
- 编号冲突。
- 表格过宽。
- 图片过大。
- 引用目标缺失。

### 13.3 人工修正配置

需要支持人工通过 JSON/YAML 修正：

```yaml
overrides:
  - source_ref: paragraph:12
    node_type: heading
    level: 2
  - source_ref: paragraph:35
    node_type: caption
    caption_type: figure
    bind_to: image:4
  - semantic_id: heading.level_2
    style_name: 二级标题
```

重新运行时，人工修正应优先于规则和 AI。

---

## 14. 批处理与任务管理需要增强

当前已有 `process_batch()`，但企业级产品需要完整任务管理。

### 14.1 批处理输入能力

需要支持：

- 单文件。
- 文件夹。
- 递归文件夹。
- 文件清单 CSV/JSON。
- 多模板映射。
- 输出目录规则。
- 失败继续。
- 失败重试。
- 跳过已处理文件。
- 文件 hash 去重。

### 14.2 批处理结果汇总

输出：

```text
batch_summary.json
batch_summary.html
batch_success.csv
batch_failed.csv
batch_review_required.csv
```

汇总字段：

- 文件名。
- 输入路径。
- 模板 UID。
- 输出路径。
- 状态。
- issue_count。
- blocking_issue_count。
- review_required_count。
- 处理耗时。
- 错误摘要。

### 14.3 任务可恢复

需要支持：

- 每个文件独立 run_dir。
- 中断后继续。
- 已成功文件跳过。
- 已失败文件重试。
- 临时文件清理。
- 异常退出时保存当前进度。

### 14.4 并发处理

企业级批量能力应支持：

- 并发数配置。
- 内存上限配置。
- 大文件串行处理。
- 模板扫描缓存共享。
- 日志线程安全。
- 输出路径冲突处理。

---

## 15. 性能与大文档能力需要补齐

需要建立性能目标：

| 文档规模 | 目标 |
|---|---|
| 10 页以内 | 秒级完成 |
| 50 页 | 稳定完成，质量报告完整 |
| 100 页 | 可接受耗时，内存稳定 |
| 300 页 | 不崩溃，可批处理，可追踪 |
| 1000 页 | 明确是否支持，若不支持应前置拦截 |

需要补充：

- 大文档基准测试。
- 内存使用监控。
- 操作耗时统计。
- 模板缓存。
- AI 结果缓存。
- 图片处理限流。
- JSON 中间产物压缩选项。
- 日志滚动。
- 超时控制。

---

## 16. 配置体系需要产品化

当前配置分散在 CLI 参数、模板 profile、默认值和代码中。企业级产品需要统一配置层。

建议：

```text
config/
  app.yaml
  recognition.yaml
  render.yaml
  quality.yaml
  batch.yaml
  security.yaml
```

配置内容包括：

- 默认识别模式。
- 是否启用 AI。
- AI 超时。
- 是否保留原编号。
- 是否清除直接格式。
- 是否允许修改正文文本。
- 是否启用 rebuild。
- 最大文件大小。
- 最大页数。
- 最大并发数。
- 输出目录规则。
- 日志级别。
- 质量门禁阈值。
- unsupported 操作策略。

配置加载优先级：

```text
CLI 参数 > 任务配置 > 模板 profile > app.yaml > 默认值
```

---

## 17. 命令行与开发者接口需要完善

### 17.1 CLI 命令需要完整

建议 CLI 包括：

```powershell
# 单文件处理
python -m document_engine.cli.main process --input a.docx --template tpl_xxx --output out

# 批处理
python -m document_engine.cli.main batch --input-dir docs --template tpl_xxx --output out

# 模板构建
python -m document_engine.cli.main template build --template template.docx

# 模板校验
python -m document_engine.cli.main template validate tpl_xxx

# 只抽取 raw
python -m document_engine.cli.main extract --input a.docx --output raw.json

# 只识别结构
python -m document_engine.cli.main recognize --raw raw.json --output recognize.json

# 只构建树
python -m document_engine.cli.main build-tree --recognize recognize.json --output tree.json

# 只构建渲染计划
python -m document_engine.cli.main build-render --tree tree.json --template tpl_xxx --output render.json

# 从 RenderTree 渲染
python -m document_engine.cli.main render --render render.json --input a.docx --output styled.docx

# 质量检查
python -m document_engine.cli.main quality --run-dir output/run_xxx
```

### 17.2 Python SDK 需要稳定

企业内部系统可能需要调用 Python API。

建议暴露：

```python
from document_engine import DocumentEngine

engine = DocumentEngine(config="config/app.yaml")
result = engine.process(
    input_path="input.docx",
    template="tpl_xxx",
    output_dir="output"
)
```

返回对象应包含：

- status。
- styled_docx。
- quality_report。
- run_dir。
- issues。
- metrics。

---

## 18. 输出产物与交付目录需要标准化

当前 run_dir 已经输出多个中间产物，但企业级产品需要固定目录结构。

建议：

```text
output/
  runs/
    20260623_153000_input_name/
      input_copy.docx
      styled.docx
      raw_document.json
      recognize.json
      tree.json
      render.json
      render_report.json
      quality_report.json
      quality_report.html
      audit_log.json
      run_result.json
      logs/
        process.log
      review/
        review.html
        review_items.json
  delivery/
    input_name_styled.docx
  batch_summary.json
  batch_summary.html
```

需要明确：

- 哪些是正式交付文件。
- 哪些是调试产物。
- 哪些是审计产物。
- 哪些可以清理。
- 哪些必须长期保留。

---

## 19. 日志、审计与可观测性需要增强

### 19.1 日志体系

需要输出：

- 控制台日志。
- 文件日志。
- 每个 run 独立日志。
- 批处理总日志。
- 错误堆栈日志。
- 结构化 JSON 日志。

日志字段：

```json
{
  "timestamp": "2026-06-23T15:30:00+08:00",
  "level": "INFO",
  "run_id": "run_xxx",
  "file": "input.docx",
  "stage": "render",
  "event": "operation_failed",
  "node_id": "node_012",
  "source_ref": "paragraph:12",
  "message": "style not found"
}
```

### 19.2 审计日志

审计日志不仅记录异常，还应记录所有关键决策：

- 模板选择。
- 样式锚点选择。
- 识别规则命中。
- AI 调用。
- 标题层级修复。
- 题注绑定。
- 编号生成。
- 样式复制。
- unsupported 操作。
- 渲染失败 fallback。
- 质量门禁判断。

### 19.3 运行指标

需要记录：

- 总耗时。
- 各阶段耗时。
- 文件大小。
- 页数估计。
- 段落数。
- 表格数。
- 图片数。
- 操作数量。
- 成功操作数。
- 失败操作数。
- AI 调用次数。
- 内存峰值。

---

## 20. 异常处理与失败策略需要标准化

企业级产品不能出现“异常后直接退出且无可读报告”的情况。

### 20.1 异常分类

建议分类：

- `InputError`
- `TemplateError`
- `RecognitionError`
- `TreeBuildError`
- `RenderTreeError`
- `RenderError`
- `QualityError`
- `OutputError`
- `ExternalDependencyError`
- `UnsupportedFeatureError`

### 20.2 失败策略

每个阶段必须定义：

| 失败位置 | 策略 |
|---|---|
| 输入预检失败 | blocked，停止 |
| 模板加载失败 | blocked，停止 |
| 部分识别低置信度 | review_required，继续 |
| AI 调用失败 | fallback rules，继续 |
| 树构建严重错误 | blocked，停止 |
| 个别样式缺失 | review_required 或 blocked，由模板规则决定 |
| 非关键 operation unsupported | review_required，继续 |
| 关键 operation 失败 | blocked |
| 输出 DOCX 保存失败 | failed |

### 20.3 失败后产物保留

即使失败，也应尽可能保留：

- 已生成的 raw_document。
- 已生成的 recognize。
- 已生成的 tree。
- audit_log。
- error_report。
- process.log。

---

## 21. 安全、权限与隐私需要补充

企业文档可能包含敏感信息，产品必须考虑安全。

需要补充：

- 输入路径安全检查，防止路径穿越。
- 输出路径安全检查。
- 临时文件清理。
- 日志脱敏。
- AI 调用脱敏。
- 禁止上传宏执行。
- 加密文档处理策略。
- 文件 hash 记录。
- 操作人员记录。
- 模板权限控制。
- 批处理任务隔离。
- 敏感词或密级标识检测。

如果未来做 Web 产品，还需要：

- 用户登录。
- 权限分组。
- 模板访问控制。
- 文件下载授权。
- 任务操作审计。
- 数据保留策略。
- 删除策略。

---

## 22. 测试体系需要企业级完善

### 22.1 单元测试

需要覆盖：

- RawDocument 序列化。
- DOCX 抽取。
- 中文规则识别。
- 标题层级判断。
- 题注识别。
- DocumentTree 构建。
- 标题跳级修复。
- 题注绑定。
- NumberingEngine。
- TemplateProfile 加载。
- 样式锚点检测。
- RenderTree 构建。
- RenderOperation 生成。
- QualityChecker。

### 22.2 集成测试

需要覆盖：

- DOCX 单文件端到端。
- DOCX + 模板包。
- DOCX + template_uid。
- 批处理。
- 样式复制。
- 表格处理。
- 图片处理。
- 失败恢复。
- 无 AI key 运行。
- AI 失败 fallback。

### 22.3 回归样例库

必须建立真实样本文档库：

```text
tests/fixtures/docx_cases/
  simple_headings.docx
  chinese_numbering.docx
  figures_and_captions.docx
  tables_and_captions.docx
  formulas.docx
  complex_tables.docx
  long_report_100_pages.docx
  bad_heading_jump.docx
  missing_captions.docx
  template_conflict.docx
```

每个样例应配套：

```text
expected_tree.json
expected_render.json
expected_quality.json
expected_metrics.json
```

### 22.4 输出文件可打开测试

每个 `styled.docx` 必须经过：

- zip 结构完整性检查。
- Word XML 解析检查。
- 样式存在性检查。
- 关键段落样式检查。
- 可选：Windows Word COM 打开检查。
- 可选：LibreOffice headless 转 PDF 检查。

### 22.5 性能测试

需要建立：

- 10 页文档。
- 50 页文档。
- 100 页文档。
- 300 页文档。
- 大图片文档。
- 多表格文档。
- 批处理 100 份文档。

---

## 23. 文档体系需要补充

企业级产品至少需要以下文档：

```text
docs/
  product_overview.md
  architecture.md
  data_model.md
  raw_document_schema.md
  recognition_schema.md
  document_tree_schema.md
  render_tree_schema.md
  template_package_spec.md
  semantic_style_contract.md
  renderer_operations.md
  quality_report_spec.md
  cli_usage.md
  python_sdk_usage.md
  deployment.md
  testing_guide.md
  troubleshooting.md
  legacy_migration.md
```

重点文档要求：

- **架构文档**：解释 RawDocument、Recognition、DocumentTree、RenderTree、Renderer、Quality 的关系。
- **模板规范**：告诉模板维护人员如何准备 template.docx 和锚点。
- **质量报告规范**：告诉用户如何判断结果是否可交付。
- **故障排查文档**：说明样式缺失、乱码、图片异常、表格异常、unsupported 操作如何处理。
- **开发者文档**：说明如何扩展输入适配器、识别规则、渲染操作和质量检查项。

---

## 24. 部署与运行环境需要标准化

### 24.1 本地 CLI 产品

需要支持：

- Windows 环境。
- Python 版本锁定。
- requirements 或 pyproject。
- 一键安装。
- 一键运行示例。
- 输出目录固定。
- 日志目录固定。

### 24.2 Windows 增强能力

如果使用 Word COM，需要明确：

- 只能在 Windows + Microsoft Word 环境下启用。
- 不适合无桌面 Linux 服务端。
- 批处理时要处理 Word 进程残留。
- 异常时要清理 COM 实例。

### 24.3 服务化部署

如果未来做企业服务端，需要补充：

- FastAPI 服务接口。
- 文件上传接口。
- 任务创建接口。
- 任务状态接口。
- 文件下载接口。
- 模板管理接口。
- 任务队列。
- worker。
- 存储目录。
- 权限校验。
- 日志审计。

---

## 25. 产品交互与用户体验需要补充

即使当前先做 CLI，也要考虑最终产品体验。

需要补充：

- 任务提交页。
- 模板选择页。
- 处理进度页。
- 结果下载页。
- 质量报告页。
- 人工复核页。
- 模板管理页。
- 错误详情页。
- 批处理汇总页。

对于非技术用户，不能只提供 JSON，需要提供：

- 可读的 HTML 报告。
- 明确的成功/失败状态。
- 明确的处理建议。
- 可下载的结果文件。
- 可下载的问题清单。

---

## 26. 企业级验收标准

### 26.1 功能验收

产品应满足：

- 能处理标准 DOCX 文档。
- 能识别 1–6 级标题。
- 能识别正文、图、表、公式题注。
- 能构建合法 DocumentTree。
- 能构建合法 RenderTree。
- 能加载 DOCX 模板。
- 能生成样式锚点。
- 能复制模板样式。
- 能输出 styled.docx。
- 能输出完整质量报告。
- 能批量处理文档。

### 26.2 质量验收

建议企业级最低门槛：

| 指标 | 要求 |
|---|---|
| DOCX 输出可打开率 | 100% |
| 主流程异常崩溃率 | 0% |
| 样式应用成功率 | ≥ 98% |
| 标题识别准确率 | ≥ 95% |
| 图表题注识别准确率 | ≥ 90% |
| 质量报告生成率 | 100% |
| unsupported 操作报告率 | 100% |
| 批处理结果汇总生成率 | 100% |
| 失败任务可定位率 | 100% |

### 26.3 安全验收

应满足：

- 不执行宏。
- 不泄露文档内容到日志。
- AI 调用可关闭。
- AI 调用可脱敏。
- 临时文件可清理。
- 输出路径受控。
- 任务操作可审计。

### 26.4 可维护性验收

应满足：

- 主入口唯一。
- 数据模型文档完整。
- 模板规范完整。
- CLI 帮助完整。
- 单元测试通过。
- 集成测试通过。
- 回归样例可运行。
- 新旧模块边界清晰。
- 关键异常有测试覆盖。

---

## 27. 必须补充调整的完整清单

以下清单可直接作为开发 Todo 总表。

### 27.1 架构与主线

- [ ] 明确 `src/document_engine` 为唯一主线。
- [ ] 标记根目录 `main.py` 为 legacy。
- [ ] 建立 legacy 迁移边界。
- [ ] 统一 RawDocument、Recognition、DocumentTree、RenderTree、QualityReport 模型。
- [ ] 建立模块依赖规则。
- [ ] 清理重复工具函数。
- [ ] 建立统一异常体系。

### 27.2 输入抽取

- [ ] 增强段落 run 抽取。
- [ ] 增强表格合并单元格抽取。
- [ ] 增强图片关系抽取。
- [ ] 增强公式对象抽取。
- [ ] 增强页眉页脚抽取。
- [ ] 增强 section 信息抽取。
- [ ] 增强 source_ref 粒度。
- [ ] 增加输入预检。

### 27.3 中文识别

- [ ] 修复全部中文乱码。
- [ ] 统一 UTF-8 编码。
- [ ] 建立中文规则配置文件。
- [ ] 增加中文标题测试。
- [ ] 增加图题、表题、公式题注测试。
- [ ] 增加摘要、目录、参考文献、附录测试。
- [ ] 增强规则命中解释。
- [ ] 增强 AI fallback 稳定性。

### 27.4 DocumentTree

- [ ] 增强节点字段。
- [ ] 增强标题层级修复审计。
- [ ] 增强内容挂载规则。
- [ ] 增强题注绑定规则。
- [ ] 增强树校验。
- [ ] 增强节点 provenance。

### 27.5 RenderTree

- [ ] 标准化 RenderOperation schema。
- [ ] 增强 operation preconditions。
- [ ] 增强 operation failure policy。
- [ ] 增强样式缺失审计。
- [ ] 增强编号结果记录。
- [ ] 增强 RenderTree 校验。

### 27.6 模板系统

- [ ] 标准化模板包目录。
- [ ] 标准化 semantic id 契约。
- [ ] 增强样式锚点检测。
- [ ] 增强样式锚点置信度。
- [ ] 增强样式冲突处理。
- [ ] 增强模板仓库 CLI。
- [ ] 增强模板版本管理。
- [ ] 增强模板校验报告。
- [ ] 增强样式复制完整性。
- [ ] 增强 numbering/theme/fontTable 复制。

### 27.7 Word 渲染

- [ ] 增强 `inplace` 定位。
- [ ] 增强段落样式应用。
- [ ] 增强正文 run 保留。
- [ ] 增强标题编号。
- [ ] 增强图题编号。
- [ ] 增强表题编号。
- [ ] 实现 `resize_image`。
- [ ] 实现 `repeat_table_header`。
- [ ] 实现 `set_caption_text`。
- [ ] 实现基础页眉页脚。
- [ ] 实现基础目录策略。
- [ ] 增加 OOXML backend。
- [ ] 可选增加 Word COM backend。

### 27.8 表格、图片、公式

- [ ] 表格宽度适配。
- [ ] 表格居中。
- [ ] 表头重复。
- [ ] 单元格边距。
- [ ] 表格边框。
- [ ] 图片居中。
- [ ] 图片缩放。
- [ ] 图片与题注同页。
- [ ] 公式识别。
- [ ] 公式编号。
- [ ] 复杂公式 unsupported 报告。

### 27.9 质量报告

- [ ] 标准化 issue schema。
- [ ] 标准化 status。
- [ ] 增强 metrics。
- [ ] 增强 HTML 报告。
- [ ] 增强 source_ref 定位。
- [ ] 增强 operation 定位。
- [ ] 增强建议动作。
- [ ] 建立质量门禁。

### 27.10 人工复核

- [ ] 输出 review_package。
- [ ] 建立 review_items.json。
- [ ] 建立 review.html。
- [ ] 支持人工 override。
- [ ] override 优先于规则和 AI。
- [ ] 支持复核后重新运行。

### 27.11 批处理

- [ ] 增强批处理输入。
- [ ] 增强失败重试。
- [ ] 增强断点续跑。
- [ ] 增强批处理汇总。
- [ ] 增强并发控制。
- [ ] 增强输出交付目录。

### 27.12 性能

- [ ] 建立 10/50/100/300 页性能测试。
- [ ] 增加阶段耗时统计。
- [ ] 增加内存监控。
- [ ] 增加模板缓存。
- [ ] 增加 AI 缓存。
- [ ] 增加大文件保护。

### 27.13 配置与接口

- [ ] 建立 app.yaml。
- [ ] 建立 recognition.yaml。
- [ ] 建立 render.yaml。
- [ ] 建立 quality.yaml。
- [ ] 建立 batch.yaml。
- [ ] 完善 CLI。
- [ ] 提供 Python SDK。

### 27.14 日志与审计

- [ ] 建立 run 级日志。
- [ ] 建立批处理日志。
- [ ] 建立结构化 JSON 日志。
- [ ] 增强 audit_log。
- [ ] 记录关键决策。
- [ ] 记录失败 fallback。

### 27.15 安全

- [ ] 路径安全检查。
- [ ] 临时文件清理。
- [ ] 日志脱敏。
- [ ] AI 脱敏。
- [ ] 宏检测。
- [ ] 加密文档策略。
- [ ] 权限与审计预留。

### 27.16 测试与文档

- [ ] 建立完整单元测试。
- [ ] 建立端到端集成测试。
- [ ] 建立真实样例回归库。
- [ ] 建立输出 DOCX 可打开测试。
- [ ] 建立模板测试。
- [ ] 建立性能测试。
- [ ] 补充架构文档。
- [ ] 补充模板规范。
- [ ] 补充质量报告规范。
- [ ] 补充 CLI 使用文档。
- [ ] 补充故障排查文档。

---

## 28. 最终企业级产品形态

完成上述补充调整后，项目应形成以下产品形态：

```text
企业文档自动排版引擎
  输入：DOCX / TXT / Markdown / OCR JSON / 受限 PDF
  模板：DOCX 模板包 / template_uid / JSON profile
  核心：RawDocument -> Recognition -> DocumentTree -> RenderTree -> Renderer
  输出：styled.docx + 全量中间产物 + 质量报告 + 复核包
  管理：模板仓库、批处理、日志审计、质量门禁、人工复核
  扩展：规则扩展、模板扩展、渲染后端扩展、质量检查扩展
```

产品的最终交付标准不是“程序能跑”，而是：

- 能稳定处理真实企业报告。
- 能复用真实企业模板。
- 能解释每一次识别和排版决策。
- 能报告所有未完成、失败和高风险操作。
- 能让人工在必要时介入复核。
- 能批量处理并生成可信交付物。
- 能被开发团队长期维护和扩展。

---

## 29. 核心结论

当前项目已经具备企业级产品的架构雏形，最大价值在于已经建立了 `RawDocument -> Recognition -> DocumentTree -> RenderTree -> Renderer -> Quality` 的结构化处理闭环。

要达到企业级产品，后续重点不是继续堆叠零散功能，而是围绕以下主线补齐：

1. **主线收敛**：统一到 `src/document_engine`，冻结 legacy 扩展。
2. **输入事实增强**：把 DOCX 抽取从轻量解析升级为完整结构事实抽取。
3. **中文规则稳定**：修复编码、配置化规则、增强中文样例测试。
4. **模板治理**：把模板包、语义样式契约、锚点仓库、样式复制做成可管理体系。
5. **渲染高保真**：补齐标题、正文、图表、题注、页眉页脚、目录、表格、图片等核心 Word 能力。
6. **质量门禁**：让 quality_report 成为判断结果是否可交付的核心依据。
7. **人工复核**：承认复杂文档存在不确定性，建立 review 闭环。
8. **批量与工程化**：补齐批处理、性能、异常恢复、日志审计、安全、测试和文档。

只有完成这些补充调整，项目才能从“可运行的自动排版原型”升级为“可交付、可复核、可扩展、可维护的企业级文档自动排版产品”。
