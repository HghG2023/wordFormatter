# 企业级 Word 报告模板样式锚点构建机制设计方案

## 1. 文档定位

本文档用于定义一套企业级的 Word 报告模板样式构建机制，服务于“基于结构化输入生成规范 Word 报告”的自动化排版项目。

本机制的核心目标不是完整解析 Word 模板，也不是由程序自定义 Word 样式，而是：

> 从真实 Word 报告模板中抽取少量可信的“样式锚点”，将输入结构中的语义节点映射到这些锚点，并在生成新文档时复制模板中已有格式，实现稳定、可控、可复用的报告排版输出。

本方案面向企业级落地，强调以下原则：

1. 样式来源必须真实可靠；
2. 不自定义字体、字号、缩进、行距等格式细节；
3. 不尝试完整理解复杂报告模板；
4. 不因模板内部样式混乱而失败；
5. 必须有明确的映射、缓存、校验、失败和验收机制；
6. 后续可与 DocumentTree / RenderTree / WordRenderer 流程稳定集成。

---

## 2. 背景与问题定义

### 2.1 项目背景

在长篇 Word 报告自动排版场景中，系统需要将已经解析出的结构化内容，例如标题、正文、图题、表题、表格、列表等，按照某个单位、项目或部门既有的 Word 报告格式输出。

传统方案通常有两类：

第一类是程序内置样式规则，例如规定一级标题使用某字体、字号、加粗、居中等。

第二类是完整解析模板文档，试图理解模板中的所有标题、正文、编号、图表、页眉页脚、目录、分节等结构。

这两类方案在企业真实文档环境中都存在较大问题。

### 2.2 现实复杂性

企业报告模板往往不是干净的空白模板，而是完整的历史报告、合并报告、修改报告或格式样例文档，可能包含：

1. 大篇幅正文结构；
2. 多级标题；
3. 多种正文样式；
4. 多个来源文档合并后残留的重复样式；
5. 相同视觉效果但不同 Word 样式名；
6. 标题编号与手动编号混用；
7. 直接格式覆盖样式定义；
8. 表格样式和单元格直接格式混合；
9. 图题、表题、正文样式不统一；
10. 页眉页脚、目录、分节、批注、修订痕迹等复杂元素。

因此，完整解析整份模板不仅没有必要，而且容易引入错误判断。

### 2.3 核心问题

系统真正需要解决的问题不是：

> 这份模板的完整结构是什么？

而是：

> 对于输入结构中的某类节点，例如一级标题、正文、图题、表题，应该复制模板中哪个已有段落或表格的格式？

因此，本机制将问题收敛为：

> 在复杂 Word 报告模板中，为每个需要输出的语义样式字段，找到一个可靠的样式锚点。

---

## 3. 总体设计结论

本项目应采用：

> **模板样式锚点机制，Template Style Anchor Mechanism。**

该机制的核心是建立以下映射关系：

```text
semantic_id -> template_anchor -> copy_mode
```

例如：

```text
heading.1        -> 模板中某个一级标题段落      -> clone_paragraph_skeleton
paragraph.body   -> 模板中某个正文段落          -> style_ref_plus_direct_format
caption.figure   -> 模板中某个图题段落          -> clone_paragraph_skeleton
table.default    -> 模板中某个表格              -> clone_table_skeleton
```

系统不关心这个样式具体是宋体、仿宋、三号、1.5 倍行距还是固定值 28 磅。

系统只关心：

> 这个节点应该复制模板中的哪个格式锚点。

---

## 4. 核心原则

### 4.1 Word 模板是唯一真实样式来源

模板 `.docx` 是唯一的样式事实来源。

系统不得在程序中自定义以下格式细节：

1. 字体；
2. 字号；
3. 加粗；
4. 颜色；
5. 行距；
6. 段前段后；
7. 首行缩进；
8. 对齐方式；
9. 表格边框；
10. 表格行高；
11. 表格列宽；
12. 图片居中规则；
13. 编号样式；
14. 题注样式。

系统可以复制模板中的已有格式，但不得自行解释、重建或生成格式规则。

### 4.2 不完整解析模板

系统不以完整理解模板文档为目标。

不做：

1. 不解析完整章节结构；
2. 不还原整篇报告逻辑；
3. 不清洗所有样式；
4. 不合并重复样式；
5. 不统一模板内部混乱样式；
6. 不试图判断模板中所有段落的语义；
7. 不分析所有页眉页脚、目录、批注、修订等复杂结构。

只做：

1. 扫描候选段落；
2. 扫描候选表格；
3. 识别可复制样式锚点；
4. 建立语义字段与锚点的映射；
5. 校验锚点是否有效；
6. 缓存映射结果；
7. 渲染时复制锚点格式。

### 4.3 不解决模板混乱，只选择可用锚点

真实企业报告可能存在多个视觉相同但样式定义不同的正文样式，例如：

```text
正文
正文1
正文缩进
Normal
Body Text
BodyText1
```

系统不需要判断哪个样式是“最标准的正文”，也不需要合并它们。

系统只需要为 `paragraph.body` 选择一个可靠锚点，并在后续输出中统一复制该锚点格式。

### 4.4 JSON 不作为样式降级方案

JSON 可以用于定义输入结构需要哪些语义样式字段，也可以保存模板解析后的样式锚点映射。

但 JSON 不得作为 Word 样式来源。

当 `.docx` 模板失败时，不允许通过 JSON 自定义样式降级生成文档。

### 4.5 AI 只能辅助识别，不能直接定义样式

AI 可以参与复杂模板中的锚点候选识别，例如判断某个段落更像一级标题、正文或图题。

但 AI 不得：

1. 生成字体字号等样式细节；
2. 替代 `.docx` 作为样式来源；
3. 绕过校验规则；
4. 在模板失败时生成降级样式；
5. 每次渲染时重新判断样式。

AI 的位置应限定为：

> 辅助挑选样式锚点，而不是定义样式。

---

## 5. 核心概念定义

### 5.1 Semantic ID

`semantic_id` 是系统内部对文档结构样式语义的统一命名。

例如：

```text
heading.1
heading.2
heading.3
paragraph.body
paragraph.abstract
caption.figure
caption.table
table.default
list.numbered
list.bullet
quote.block
```

`semantic_id` 与 Word 样式名不同。

Word 样式名可能是：

```text
标题 1
Heading 1
正文
Normal
图题
Caption
```

而 `semantic_id` 是系统内部稳定字段，用于连接输入结构与模板锚点。

### 5.2 Style Anchor

`StyleAnchor` 是模板中某个可复制格式的来源对象。

它可以是：

1. 一个段落；
2. 一个表格；
3. 一个列表项；
4. 一个题注段落；
5. 一个标题段落。

示例：

```json
{
  "semantic_id": "heading.1",
  "anchor_type": "paragraph",
  "paragraph_index": 12,
  "text_sample": "第一章 项目概述",
  "style_id": "Heading1",
  "style_name": "标题 1",
  "copy_mode": "clone_paragraph_skeleton",
  "source": "explicit_marker",
  "confidence": 1.0
}
```

### 5.3 Copy Mode

`copy_mode` 表示从锚点复制格式的方式。

主要包括：

1. `style_ref_only`；
2. `style_ref_plus_direct_format`；
3. `clone_paragraph_skeleton`；
4. `clone_table_skeleton`；
5. `style_ref_plus_numPr`。

不同语义节点可以采用不同复制策略。

### 5.4 Style Anchor Mapping

`StyleAnchorMapping` 是模板解析成功后的核心结果。

它记录：

```text
semantic_id -> StyleAnchor
```

后续 WordRenderer 根据该映射完成格式复制。

### 5.5 Template Repository

`TemplateRepository` 是模板缓存仓库。

负责：

1. 保存原始模板；
2. 保存模板 hash；
3. 保存锚点映射；
4. 避免重复解析；
5. 管理模板版本；
6. 提供渲染阶段读取能力。

---

## 6. 系统总体架构

### 6.1 架构总览

```text
                 ┌────────────────────────┐
                 │       input tree        │
                 │  结构化内容与语义节点    │
                 └───────────┬────────────┘
                             │
                             ▼
┌────────────────────────────────────────────────┐
│                 RenderTree 层                   │
│  将输入内容转换为可渲染节点，保留 semantic_id     │
└───────────────────────┬────────────────────────┘
                        │
                        ▼
┌────────────────────────────────────────────────┐
│           Template Style Anchor Mechanism       │
│                                                │
│  1. 读取模板 docx                               │
│  2. 扫描候选段落和表格                           │
│  3. 识别样式锚点                                 │
│  4. 建立 semantic_id -> anchor 映射              │
│  5. 缓存 mapping                                 │
└───────────────────────┬────────────────────────┘
                        │
                        ▼
┌────────────────────────────────────────────────┐
│                 WordRenderer                   │
│                                                │
│  根据 semantic_id 查找模板锚点                   │
│  复制锚点格式或 XML 骨架                         │
│  生成最终 Word 报告                              │
└────────────────────────────────────────────────┘
```

### 6.2 关键模块

系统建议拆分为以下模块：

```text
template_style/
  __init__.py

  repository.py
    TemplateRepository
    compute_sha256()
    find_by_hash()
    save_template()
    load_mapping()

  scanner.py
    DocxLightScanner
    scan_paragraphs()
    scan_tables()
    scan_styles()
    scan_numbering()

  anchor_detector.py
    AnchorDetector
    detect_by_marker()
    detect_by_anchor_table()
    detect_by_rule()
    detect_by_ai_candidate()

  anchor_mapping.py
    StyleAnchor
    StyleAnchorMapping
    load_mapping()
    save_mapping()

  validator.py
    AnchorValidator
    validate_required_anchors()
    validate_anchor_exists()
    validate_style_ref_exists()
    validate_copy_mode()
    validate_mapping_consistency()

  copier.py
    ParagraphFormatCopier
    copy_style_ref()
    copy_direct_pPr()
    copy_direct_rPr()
    clone_paragraph_skeleton()

    TableFormatCopier
    clone_table_skeleton()

  builder.py
    TemplateAnchorBuilder
    build()

  errors.py
    TemplateReadError
    AnchorNotFoundError
    AnchorValidationError
    MappingConflictError
```

---

## 7. 输入输出设计

### 7.1 输入一：模板 docx

主要输入为真实 `.docx` 文件。

该文件可以是：

1. 空白模板；
2. 历史报告；
3. 已排版报告；
4. 标准格式样例；
5. 合并报告；
6. 单位给定格式文件。

系统不要求它是干净模板。

但它必须满足：

1. 是合法 `.docx`；
2. 可解压；
3. 包含 `word/document.xml`；
4. 包含 `word/styles.xml`；
5. 对需要映射的语义字段，存在可复制样式锚点。

### 7.2 输入二：Required Semantic IDs

系统需要知道当前输出任务必须支持哪些语义样式。

示例：

```json
{
  "required_semantic_ids": [
    "heading.1",
    "heading.2",
    "heading.3",
    "paragraph.body",
    "caption.figure",
    "caption.table",
    "table.default"
  ]
}
```

该定义不是样式定义，而是需求清单。

### 7.3 输入三：可选锚点提示

为了提升可靠性，可以支持用户或上游流程提供显式锚点提示。

例如：

```json
{
  "anchor_hints": {
    "heading.1": {
      "text_contains": "第一章"
    },
    "paragraph.body": {
      "paragraph_index": 38
    }
  }
}
```

### 7.4 输出一：style_anchor_mapping.json

模板解析成功后，输出核心映射文件。

示例：

```json
{
  "template_uid": "tpl_8f31a2c9",
  "source_filename": "某单位报告模板.docx",
  "source_sha256": "8f31a2c9f0a...",
  "mapping_version": "1.0",
  "created_at": "2026-06-23T16:00:00+08:00",
  "required_semantic_ids": [
    "heading.1",
    "heading.2",
    "heading.3",
    "paragraph.body",
    "caption.figure",
    "caption.table",
    "table.default"
  ],
  "anchors": {
    "heading.1": {
      "semantic_id": "heading.1",
      "anchor_type": "paragraph",
      "paragraph_index": 12,
      "text_sample": "第一章 项目概述",
      "style_id": "Heading1",
      "style_name": "标题 1",
      "copy_mode": "clone_paragraph_skeleton",
      "source": "explicit_marker",
      "confidence": 1.0
    },
    "paragraph.body": {
      "semantic_id": "paragraph.body",
      "anchor_type": "paragraph",
      "paragraph_index": 39,
      "text_sample": "本项目围绕系统建设需求展开……",
      "style_id": "Normal",
      "style_name": "正文",
      "copy_mode": "style_ref_plus_direct_format",
      "source": "rule_detected",
      "confidence": 0.93
    }
  }
}
```

### 7.5 输出二：validation_report.json

保存模板锚点校验结果。

示例：

```json
{
  "valid": true,
  "errors": [],
  "warnings": [
    {
      "code": "MULTIPLE_BODY_CANDIDATES",
      "message": "检测到多个正文候选样式，已选择 paragraph_index=39 作为正文锚点。"
    }
  ],
  "coverage": {
    "required_total": 7,
    "mapped_total": 7,
    "coverage_rate": 1.0
  }
}
```

### 7.6 输出三：模板仓库目录

建议保存结构：

```text
template_repository/
  index.json
  packages/
    tpl_8f31a2c9/
      source.docx
      style_anchor_mapping.json
      validation_report.json
      scan_summary.json
```

---

## 8. 锚点识别机制

### 8.1 锚点识别优先级

锚点识别采用多级策略，优先级如下：

```text
显式内联标记
  >
样式锚点表
  >
用户指定 hint
  >
规则识别
  >
AI 候选识别
  >
失败或人工确认
```

### 8.2 显式内联标记

用户可以在模板中插入标记：

```text
[[style:heading.1]] 第一章 项目概述
[[style:paragraph.body]] 这是正文样例。
[[style:caption.figure]] 图 1 系统架构图
[[style:caption.table]] 表 1 指标对照表
```

系统读取该段落，将该段落作为对应语义字段的锚点。

标记只用于模板解析，不进入最终生成文档。

### 8.3 样式锚点表

模板中可以提供一个样式锚点表：

| semantic_id | 示例内容 |
|---|---|
| heading.1 | 一级标题样式示例 |
| paragraph.body | 正文样式示例 |
| caption.figure | 图题样式示例 |
| caption.table | 表题样式示例 |

系统读取“示例内容”所在单元格中的段落样式，作为对应锚点。

该方式适合不希望污染正文内容的企业模板。

### 8.4 用户指定 hint

如果用户或上游流程知道某个段落位置，可以直接指定：

```json
{
  "anchor_hints": {
    "paragraph.body": {
      "paragraph_index": 39
    }
  }
}
```

系统仍然需要校验该段落是否存在、是否可复制。

### 8.5 规则识别

当模板没有显式标记时，系统可以通过轻量扫描和规则识别候选锚点。

#### 8.5.1 一级标题候选规则

一级标题候选通常具备：

1. 文本较短；
2. 不在表格内；
3. 样式名包含“标题”“Heading”；
4. 文本形态类似“第一章”“一、”“1 ”；
5. 字体可能加粗；
6. 段前段后可能较大；
7. 位于正文区域。

#### 8.5.2 正文候选规则

正文候选通常具备：

1. 文本长度较长；
2. 非目录；
3. 非标题；
4. 非图题；
5. 非表题；
6. 不在表格内；
7. 样式出现频率较高；
8. 位于正文区域；
9. 样式名可能包含“正文”“Normal”“Body”。

#### 8.5.3 图题候选规则

图题候选通常具备：

1. 文本以“图”开头；
2. 包含数字；
3. 文本较短；
4. 可能靠近图片；
5. 样式名可能包含“题注”“Caption”“图题”。

#### 8.5.4 表题候选规则

表题候选通常具备：

1. 文本以“表”开头；
2. 包含数字；
3. 文本较短；
4. 可能靠近表格；
5. 样式名可能包含“题注”“Caption”“表题”。

### 8.6 AI 候选识别

AI 仅在规则无法稳定判断时参与。

AI 的输入应为系统抽取出的候选摘要，而不是完整 Word 文档。

示例输入：

```json
[
  {
    "paragraph_index": 12,
    "text": "第一章 项目概述",
    "style_name": "标题 1",
    "text_length": 8,
    "in_table": false
  },
  {
    "paragraph_index": 39,
    "text": "本项目围绕系统建设需求展开……",
    "style_name": "正文1",
    "text_length": 126,
    "in_table": false
  }
]
```

AI 输出候选锚点建议：

```json
{
  "heading.1": {
    "paragraph_index": 12,
    "confidence": 0.95,
    "reason": "文本呈章节标题形式，且样式名为标题 1。"
  },
  "paragraph.body": {
    "paragraph_index": 39,
    "confidence": 0.91,
    "reason": "文本较长，位于正文区域，样式名为正文1。"
  }
}
```

AI 输出必须经过系统校验。

---

## 9. 样式复制策略

### 9.1 style_ref_only

只复制样式引用。

适用场景：

1. 模板样式定义干净；
2. 段落格式完全依赖 Word 样式；
3. 不存在关键直接格式。

复制方式：

```text
目标段落 style_id = 锚点段落 style_id
```

优点是输出文档样式干净。  
缺点是如果模板依赖直接格式，会丢失部分效果。

### 9.2 style_ref_plus_direct_format

复制样式引用，同时复制段落直接格式和运行直接格式。

适用场景：

1. 真实企业报告；
2. 正文段落；
3. 模板存在直接格式覆盖；
4. 希望尽量保持视觉一致。

复制内容包括：

1. 段落样式引用；
2. 段落属性 `pPr`；
3. 首个有效 run 的 `rPr`；
4. 编号属性 `numPr`，如适用。

这是正文类节点的默认策略。

### 9.3 clone_paragraph_skeleton

直接克隆锚点段落 XML 骨架，然后替换文本。

适用场景：

1. 标题；
2. 图题；
3. 表题；
4. 引文；
5. 公式题注；
6. 其他结构简单的段落。

优点是保真度最高。  
缺点是需要谨慎处理原段落中的域、超链接、批注、修订、复杂 run。

### 9.4 clone_table_skeleton

克隆模板中的表格骨架，清空原内容后填入新数据。

适用场景：

1. 标准数据表；
2. 指标表；
3. 参数表；
4. 汇总表；
5. 企业固定格式表格。

复制内容包括：

1. 表格样式；
2. 表格边框；
3. 表格宽度；
4. 单元格属性；
5. 表头行格式；
6. 行高；
7. 列宽；
8. 合并单元格结构，如适用。

### 9.5 推荐默认策略

| semantic_id | 推荐 copy_mode |
|---|---|
| heading.1 | clone_paragraph_skeleton |
| heading.2 | clone_paragraph_skeleton |
| heading.3 | clone_paragraph_skeleton |
| paragraph.body | style_ref_plus_direct_format |
| paragraph.abstract | style_ref_plus_direct_format |
| caption.figure | clone_paragraph_skeleton |
| caption.table | clone_paragraph_skeleton |
| quote.block | clone_paragraph_skeleton |
| list.numbered | style_ref_plus_direct_format |
| list.bullet | style_ref_plus_direct_format |
| table.default | clone_table_skeleton |

---

## 10. 与 DocumentTree / RenderTree 的关系

### 10.1 DocumentTree 层

DocumentTree 负责描述文档内容结构，不关心 Word 样式名。

示例：

```json
{
  "id": "node_001",
  "type": "heading",
  "level": 1,
  "text": "第一章 绪论"
}
```

### 10.2 RenderTree 层

RenderTree 将 DocumentTree 转换为更接近输出的渲染结构，并补充 `semantic_id`。

示例：

```json
{
  "id": "render_001",
  "node_type": "paragraph",
  "content_type": "heading",
  "text": "第一章 绪论",
  "semantic_id": "heading.1"
}
```

### 10.3 WordRenderer 层

WordRenderer 根据 `semantic_id` 查找锚点映射。

流程：

```text
RenderNode.semantic_id
  ->
StyleAnchorMapping.anchors[semantic_id]
  ->
读取 source.docx 中对应锚点
  ->
根据 copy_mode 复制格式
  ->
写入目标文档
```

### 10.4 重要边界

DocumentTree 和 RenderTree 不应该直接保存 Word 样式名。

不推荐：

```json
{
  "style_name": "标题 1"
}
```

推荐：

```json
{
  "semantic_id": "heading.1"
}
```

这样才能实现：

```text
同一份结构化内容 + 不同模板 = 不同格式 Word 输出
```

---

## 11. 模板缓存与版本管理

### 11.1 文件 hash

模板上传后，系统必须计算 SHA-256。

规则：

| 文件名 | SHA-256 | 处理 |
|---|---|---|
| 相同 | 相同 | 复用已有模板解析结果 |
| 相同 | 不同 | 视为新版本模板，重新解析 |
| 不同 | 相同 | 视为同一模板，复用解析结果 |
| 不同 | 不同 | 新模板 |

### 11.2 template_uid

模板 UID 建议由 hash 前缀生成：

```text
tpl_8f31a2c9
```

如需支持同一 hash 不同配置，可加入 required semantic set 的 hash：

```text
tpl_8f31a2c9_contract_21ab09d
```

### 11.3 Repository Index

`index.json` 示例：

```json
{
  "templates": [
    {
      "template_uid": "tpl_8f31a2c9",
      "source_filename": "某单位报告模板.docx",
      "source_sha256": "8f31a2c9f0a...",
      "status": "valid",
      "created_at": "2026-06-23T16:00:00+08:00",
      "required_semantic_ids": [
        "heading.1",
        "heading.2",
        "paragraph.body"
      ]
    }
  ]
}
```

---

## 12. 校验机制

### 12.1 校验目标

校验机制的目标是确保：

1. 每个必需语义字段都有锚点；
2. 锚点在模板中真实存在；
3. 锚点对应样式引用有效；
4. copy_mode 合法；
5. 渲染阶段可以稳定复用。

### 12.2 必需锚点覆盖率

所有 required semantic_id 必须 100% 映射成功。

如果任务要求：

```text
heading.1
heading.2
paragraph.body
caption.figure
```

则四个锚点必须全部存在。

缺少任意一个，模板构建失败。

### 12.3 锚点存在性校验

段落锚点必须满足：

1. paragraph_index 存在；
2. 段落未被删除；
3. 段落 XML 可读取；
4. 段落包含可复制格式信息。

表格锚点必须满足：

1. table_index 存在；
2. 表格 XML 可读取；
3. 表格结构可克隆；
4. 表格至少有一行一列。

### 12.4 样式引用校验

如果锚点保存了 `style_id`，则必须能在 `styles.xml` 中找到对应定义。

注意：部分段落可能没有显式 style_id，但存在直接格式。  
这类情况可以允许，但必须将 `copy_mode` 设置为 `clone_paragraph_skeleton` 或 `style_ref_plus_direct_format`，并在 validation_report 中记录 warning。

### 12.5 置信度校验

对于规则或 AI 识别出的锚点，应保存 confidence。

建议阈值：

```text
显式标记：1.0
锚点表：1.0
用户 hint：0.95
规则识别：>= 0.85
AI 候选：>= 0.90
```

低于阈值时，不自动通过。

### 12.6 冲突校验

如果同一个 semantic_id 被识别到多个候选锚点：

1. 显式标记优先；
2. 用户 hint 优先于规则；
3. 高置信度优先；
4. 如果置信度接近，则失败并要求人工选择；
5. 不允许静默随机选择。

---

## 13. 失败规则

以下情况必须失败：

1. 模板文件不存在；
2. 模板不是合法 `.docx`；
3. `.docx` 无法解压；
4. 缺少 `word/document.xml`；
5. 缺少 `word/styles.xml`；
6. required semantic_id 没有锚点；
7. 锚点段落或表格不存在；
8. 锚点样式引用无效且无法通过 XML 骨架复制；
9. copy_mode 不支持；
10. AI 或规则候选置信度不足；
11. 同一 semantic_id 存在不可解决的多锚点冲突；
12. docx 模板失败时试图使用 JSON 降级；
13. 渲染阶段找不到锚点；
14. 渲染阶段复制锚点 XML 失败。

以下情况不应该失败：

1. 模板篇幅很长；
2. 模板有很多无用样式；
3. 模板有多个正文样式；
4. 模板中有历史残留样式；
5. 模板中存在未使用样式；
6. 模板由多个报告合并而来；
7. 模板中有部分手动格式；
8. 模板中存在目录、页眉页脚、批注、修订痕迹，只要不影响锚点复制。

---

## 14. 最终实现效果

### 14.1 对用户的效果

用户上传一份真实 Word 报告模板后，系统能够：

1. 识别或接收样式锚点；
2. 建立输入结构与模板样式之间的映射；
3. 缓存该模板映射；
4. 后续使用同一模板时不重复解析；
5. 根据结构化内容生成新 Word 报告；
6. 新报告中的标题、正文、图题、表题、表格等格式来自模板；
7. 不需要用户在程序里配置字体、字号、行距等细节；
8. 模板复杂或样式混乱时，只要存在可用锚点，仍能正常工作；
9. 模板缺少必要锚点时，给出清晰失败报告。

### 14.2 对开发者的效果

开发者不需要维护大量样式规则。

系统只需要维护：

1. semantic_id 清单；
2. 锚点扫描逻辑；
3. 锚点映射文件；
4. 格式复制逻辑；
5. 校验逻辑；
6. 渲染桥接逻辑。

### 14.3 对企业交付的效果

企业可以形成一套稳定流程：

```text
上传标准报告模板
  ->
建立样式锚点映射
  ->
校验通过
  ->
模板入库
  ->
批量生成报告
  ->
输出格式与模板保持一致
```

---

## 15. 分阶段实施计划

### 15.1 第一阶段：最小可用样式锚点系统

目标：

完成段落类样式锚点构建与复制。

范围：

1. heading.1；
2. heading.2；
3. heading.3；
4. paragraph.body；
5. caption.figure；
6. caption.table。

主要任务：

1. 实现 `.docx` 文件读取；
2. 实现 SHA-256 hash；
3. 实现轻量段落扫描；
4. 实现显式标记识别；
5. 实现规则候选识别；
6. 生成 `style_anchor_mapping.json`；
7. 生成 `validation_report.json`；
8. 实现段落样式复制；
9. 输出测试 Word 报告。

阶段验收：

1. 能从模板中识别 6 类段落锚点；
2. 能将输入 RenderTree 输出为 Word；
3. 标题、正文、图题、表题格式来自模板；
4. 同一模板重复上传不重复解析；
5. 缺失必需锚点时任务失败并输出错误报告。

### 15.2 第二阶段：表格锚点复制

目标：

支持 `table.default` 锚点。

主要任务：

1. 扫描模板表格；
2. 支持显式表格锚点；
3. 支持规则识别表格候选；
4. 克隆表格 XML 骨架；
5. 清空原表格内容；
6. 写入新表格数据；
7. 保留表头、边框、宽度、单元格样式。

阶段验收：

1. 新表格边框与模板一致；
2. 表头样式与模板一致；
3. 单元格格式尽量保持一致；
4. 表格不超出页面；
5. 表格数据可正确填充。

### 15.3 第三阶段：编号与列表锚点

目标：

支持编号标题、编号列表、项目符号列表。

主要任务：

1. 解析 `numbering.xml`；
2. 识别带编号的标题锚点；
3. 识别编号列表锚点；
4. 复制 `numPr`；
5. 支持编号重启；
6. 支持多级编号。

阶段验收：

1. 多级标题编号可复用；
2. 编号列表格式与模板一致；
3. 项目符号列表格式与模板一致；
4. 编号不会错乱或丢失。

### 15.4 第四阶段：AI 辅助锚点识别

目标：

降低复杂模板的人工配置成本。

主要任务：

1. 生成候选段落摘要；
2. 调用 AI 进行候选语义判断；
3. 保存 AI 判断原因；
4. 设置置信度阈值；
5. 与规则识别结果融合；
6. 低置信度时输出人工确认清单。

阶段验收：

1. AI 不参与样式定义；
2. AI 不绕过校验；
3. AI 候选结果可解释；
4. AI 识别失败时系统安全失败；
5. AI 识别结果可缓存。

### 15.5 第五阶段：企业级工程化

目标：

形成可交付系统。

主要任务：

1. 模板仓库管理；
2. 模板版本管理；
3. 日志系统；
4. 错误报告；
5. 批量任务；
6. API 接口；
7. 单元测试；
8. 集成测试；
9. 性能测试；
10. 文档与示例模板。

阶段验收：

1. API 可稳定调用；
2. 支持批量生成；
3. 有完整日志；
4. 有完整失败报告；
5. 有可复现测试集；
6. 有部署说明；
7. 有用户操作说明。

---

## 16. 企业级交付物

### 16.1 代码交付物

应包含：

```text
template_style/
  repository.py
  scanner.py
  anchor_detector.py
  anchor_mapping.py
  validator.py
  copier.py
  builder.py
  renderer_bridge.py
  errors.py

tests/
  test_scanner.py
  test_anchor_detector.py
  test_validator.py
  test_copier.py
  test_builder.py
  test_renderer_integration.py

examples/
  sample_template.docx
  sample_input_tree.json
  sample_render_tree.json
  sample_output.docx
```

### 16.2 配置交付物

应包含：

```text
config/
  required_semantic_ids.default.json
  copy_mode_policy.json
  ai_anchor_policy.json
```

### 16.3 文档交付物

应包含：

1. 系统设计文档；
2. API 文档；
3. 模板制作说明；
4. 样式锚点标记说明；
5. 错误码说明；
6. 部署说明；
7. 测试报告；
8. 用户使用手册。

### 16.4 示例交付物

应包含：

1. 标准模板示例；
2. 显式锚点模板示例；
3. 锚点表模板示例；
4. 混乱样式报告示例；
5. 输入 RenderTree 示例；
6. 输出 Word 示例；
7. 失败案例示例。

---

## 17. 企业级验收要求

### 17.1 功能验收

必须满足：

1. 支持上传真实 `.docx` 报告模板；
2. 支持模板 hash 去重；
3. 支持显式锚点标记；
4. 支持样式锚点表；
5. 支持规则识别候选锚点；
6. 支持生成 `style_anchor_mapping.json`；
7. 支持生成 `validation_report.json`；
8. 支持 RenderTree 使用 `semantic_id` 查找样式锚点；
9. 支持标题、正文、图题、表题格式复制；
10. 支持表格骨架复制；
11. 支持模板解析失败时输出明确错误；
12. 不允许 JSON 样式降级；
13. 不允许程序自定义 Word 样式细节。

### 17.2 格式保真验收

必须满足：

1. 一级标题格式与模板锚点一致；
2. 二级标题格式与模板锚点一致；
3. 三级标题格式与模板锚点一致；
4. 正文格式与模板锚点一致；
5. 图题格式与模板锚点一致；
6. 表题格式与模板锚点一致；
7. 表格边框与模板锚点一致；
8. 表格表头格式与模板锚点一致；
9. 段落直接格式尽量保留；
10. 样式复制不依赖程序内置字体字号规则。

### 17.3 稳定性验收

必须满足：

1. 同一模板重复上传时复用缓存；
2. 同名不同内容模板可以识别为新模板；
3. 不同名相同内容模板可以复用缓存；
4. 模板中存在多个正文样式时不失败；
5. 模板中存在无用样式时不失败；
6. 模板中存在大篇幅内容时不失败；
7. 模板由多个报告合并而成时，只要锚点可用，不失败；
8. 缺少必需锚点时必须失败；
9. 失败原因必须可读、可定位；
10. 批量生成时结果一致。

### 17.4 性能验收

建议指标：

1. 50 页以内模板扫描时间不超过 5 秒；
2. 200 页以内模板扫描时间不超过 15 秒；
3. 同一模板二次使用不重新扫描；
4. 100 个 RenderTree 节点以内生成时间不超过 10 秒；
5. 1000 个 RenderTree 节点以内生成时间不超过 60 秒；
6. 模板缓存读取时间不超过 1 秒；
7. 单次任务内存使用可控，不因模板大篇幅内容线性爆炸。

具体性能指标可根据部署机器调整，但必须提供性能测试报告。

### 17.5 可维护性验收

必须满足：

1. 模块职责清晰；
2. scanner 不负责渲染；
3. detector 不负责复制格式；
4. copier 不负责判断语义；
5. validator 不修改 mapping；
6. renderer 不重新识别模板；
7. 错误码集中管理；
8. 日志可追踪；
9. 配置可外部化；
10. 测试覆盖核心流程。

### 17.6 可解释性验收

每个锚点必须能解释来源：

```json
{
  "semantic_id": "paragraph.body",
  "paragraph_index": 39,
  "text_sample": "本项目围绕系统建设需求展开……",
  "source": "rule_detected",
  "confidence": 0.93,
  "reason": "文本较长，位于正文区域，样式名包含正文。"
}
```

企业用户或开发人员必须能知道：

1. 为什么选择这个锚点；
2. 这个锚点来自模板哪里；
3. 复制模式是什么；
4. 是否有风险提示；
5. 如果失败，缺少什么。

### 17.7 安全与边界验收

必须满足：

1. 不执行模板中的宏；
2. 不信任 docx 内部外部链接；
3. 不自动访问远程资源；
4. 不解析不必要的嵌入对象；
5. 对异常 docx 做安全失败；
6. 对超大文件设置大小限制；
7. 对 XML 解析做异常捕获；
8. 日志不泄露敏感正文全文，默认只保存 text_sample 截断内容。

---

## 18. 错误码设计

建议定义以下错误码：

| 错误码 | 含义 |
|---|---|
| TEMPLATE_NOT_FOUND | 模板文件不存在 |
| TEMPLATE_INVALID_DOCX | 模板不是合法 docx |
| TEMPLATE_MISSING_DOCUMENT_XML | 缺少 document.xml |
| TEMPLATE_MISSING_STYLES_XML | 缺少 styles.xml |
| ANCHOR_REQUIRED_MISSING | 必需锚点缺失 |
| ANCHOR_PARAGRAPH_NOT_FOUND | 段落锚点不存在 |
| ANCHOR_TABLE_NOT_FOUND | 表格锚点不存在 |
| ANCHOR_STYLE_REF_INVALID | 锚点样式引用无效 |
| ANCHOR_CONFLICT | 同一 semantic_id 存在冲突锚点 |
| ANCHOR_CONFIDENCE_LOW | 候选锚点置信度不足 |
| COPY_MODE_UNSUPPORTED | 复制模式不支持 |
| RENDER_ANCHOR_NOT_FOUND | 渲染阶段找不到锚点 |
| RENDER_COPY_FAILED | 格式复制失败 |
| JSON_STYLE_FALLBACK_FORBIDDEN | 禁止 JSON 样式降级 |

---

## 19. API 设计建议

### 19.1 构建模板锚点映射

```text
POST /templates/build
```

输入：

```json
{
  "template_file": "multipart docx",
  "required_semantic_ids": [
    "heading.1",
    "heading.2",
    "paragraph.body",
    "caption.figure",
    "caption.table"
  ],
  "anchor_hints": {}
}
```

输出：

```json
{
  "success": true,
  "template_uid": "tpl_8f31a2c9",
  "mapping_path": "template_repository/packages/tpl_8f31a2c9/style_anchor_mapping.json",
  "validation_report_path": "template_repository/packages/tpl_8f31a2c9/validation_report.json"
}
```

### 19.2 查询模板映射

```text
GET /templates/{template_uid}/mapping
```

输出：

```json
{
  "template_uid": "tpl_8f31a2c9",
  "anchors": {}
}
```

### 19.3 渲染 Word

```text
POST /reports/render
```

输入：

```json
{
  "template_uid": "tpl_8f31a2c9",
  "render_tree": {}
}
```

输出：

```json
{
  "success": true,
  "output_docx": "outputs/report_20260623.docx"
}
```

---

## 20. 测试体系

### 20.1 单元测试

必须覆盖：

1. docx hash；
2. docx 轻量扫描；
3. 段落候选提取；
4. 表格候选提取；
5. 显式 marker 识别；
6. 样式锚点表识别；
7. 规则识别；
8. mapping 保存与读取；
9. validator 校验；
10. copy_mode 复制逻辑。

### 20.2 集成测试

必须覆盖：

1. 模板上传；
2. 锚点识别；
3. mapping 生成；
4. validation report 生成；
5. RenderTree 渲染；
6. 输出 Word 检查；
7. 缓存复用。

### 20.3 回归测试

至少准备以下模板：

1. 干净标准模板；
2. 完整历史报告模板；
3. 多正文样式模板；
4. 无显式 marker 模板；
5. 缺少图题模板；
6. 表格复杂模板；
7. 合并报告模板；
8. 含直接格式模板；
9. 大篇幅模板；
10. 异常 docx 模板。

---

## 21. 项目边界

### 21.1 当前阶段明确不做

第一阶段不做：

1. 完整模板结构理解；
2. 自动目录生成；
3. 页眉页脚复杂复制；
4. 分节符复杂控制；
5. 脚注尾注处理；
6. 批注和修订处理；
7. 宏执行；
8. 外部链接资源处理；
9. 全文样式清洗；
10. 多模板混合渲染。

### 21.2 后续可扩展

后续可以扩展：

1. 多模板片段拼接；
2. 封面页复制；
3. 页眉页脚复制；
4. 目录自动生成；
5. 图表自动编号；
6. 附录样式；
7. 多级编号恢复；
8. 企业模板管理后台；
9. 人工锚点选择界面；
10. AI 辅助模板诊断报告。

---

## 22. 最终企业级交付标准总结

本机制交付成功的标志是：

1. 系统能够接收真实复杂 Word 报告作为模板；
2. 系统不需要完整理解该报告；
3. 系统能够为输入结构所需语义字段找到可靠样式锚点；
4. 系统能够缓存锚点映射；
5. 系统能够基于锚点复制格式生成新报告；
6. 输出报告样式来自模板，而不是来自程序自定义；
7. 模板混乱不导致系统不可用；
8. 缺少必要锚点时系统明确失败；
9. 每个锚点来源可解释；
10. 每次输出结果可复现；
11. 后续可以稳定接入 DocumentTree、RenderTree 和 WordRenderer。

最终目标可以概括为：

> **以真实 Word 报告为样式来源，以语义结构为内容来源，以样式锚点为连接桥梁，实现企业级、可复用、可校验、可解释的自动化 Word 报告生成机制。**
