# 项目代码层面说明报告

## 1. 项目概述

本项目是一个面向 Word 文档的结构识别与自动排版引擎，核心目标不是简单复制样式，而是把 DOCX、TXT、Markdown、OCR JSON、PDF 等输入统一抽取成可追踪的结构化事实，再经过语义识别、文档树构建、模板匹配、编号布局、渲染执行和质量检查，最终输出标准化的 `styled.docx`、中间 JSON 产物与质量报告。

从当前代码看，项目存在两套实现线：

- 当前主实现：`src/document_engine`，采用包化结构，提供 `python -m document_engine.cli.main` 命令行入口。
- 兼容/历史实现：根目录 `main.py` 以及 `FileProcess`、`StructuralAnalysis`、`RenderProcess`、`FormatProcess`、`QualityProcess` 等目录，保留了早期流水线、Word COM/Python-docx 渲染、后处理和质量检查逻辑。

当前推荐使用 `src/document_engine` 作为主工程入口，旧目录更多承担兼容、模板资源、历史功能复用和对照作用。

## 2. 项目主要功能

### 2.1 文档输入抽取

项目支持将不同来源的文档转换为统一的 `RawDocument`：

- DOCX：通过 `python-docx` 读取段落、表格、图片关系、样式、位置和元数据。
- TXT：读取纯文本并转换为段落型原始项。
- Markdown：读取 Markdown 文本并保留结构线索。
- OCR JSON：接收 OCR 后的文本块数据。
- PDF：保留适配器接口，目前属于轻量或占位能力。

### 2.2 结构识别

项目通过规则识别和 AI 兜底识别判断每个原始项的语义类型，例如：

- 标题：一级、二级、三级等。
- 正文段落。
- 图题、表题、公式题注。
- 表格、图片、公式。
- 目录、摘要、参考文献、附录、致谢等特殊区域。

识别结果保存为 `recognize.json`，其中包含规则候选、AI 候选、最终候选、置信度和需要人工复核的列表。

### 2.3 文档树构建

识别结果会被转换为 `DocumentTree`：

- 以 `document` 作为根节点。
- 根据标题层级建立章节树。
- 自动修复不合理的标题跳级。
- 将正文、表格、图片、公式挂载到最近的章节节点下。
- 将题注绑定到最近或后续的图、表、公式节点。
- 记录构建过程中的审计日志。

### 2.4 模板加载与样式锚点

模板系统支持三种来源：

- DOCX 模板包：目录内包含 `template.docx` 或 `tamplate.docx`，并可包含 `styles.json`、`reflection.json`、`template_profile.json`。
- JSON profile：单个 JSON 文件定义样式、编号、布局、目录、页眉页脚和校验规则。
- 模板仓库 UID：通过 `tpl_...` 形式复用已经扫描和缓存的模板锚点。

模板锚点模块会扫描模板 DOCX，识别语义样式锚点，例如 `heading.1`、`paragraph.body`、`caption.figure`，并写入 `template_repository`，后续任务可直接复用。

### 2.5 渲染计划生成

`DocumentTree` 与模板配置组合后会生成 `RenderTree`：

- 为标题、图、表、公式生成编号。
- 为节点匹配模板样式。
- 为题注、引用、布局生成操作。
- 把渲染动作封装为 `RenderOperation`，例如 `set_text`、`apply_paragraph_style`、`clear_direct_formatting`、`set_keep_with_next`、`apply_table_style`。

### 2.6 Word 渲染

渲染器有两种模式：

- `inplace`：复制原始 DOCX，在原文档基础上定位段落/表格并应用样式和文本改写。
- `rebuild`：重新生成一个 DOCX，将结构树内容按顺序写入新文档。

当前主要依赖 `python-docx`，对复杂 Word 功能，例如真实域、目录字段、图片精确回写、表头跨页重复等，保留为 unsupported 或后续后端扩展点。

### 2.7 质量检查与报告

质量检查会汇总：

- 文档树校验结果。
- 渲染树校验结果。
- 模板样式缺失。
- 标题层级修复、题注未绑定等审计问题。
- 低置信度识别项。
- 渲染操作失败或不支持项。

输出包括 `quality_report.json` 和 `quality_report.html`。

## 3. 当前主流程

当前主流程入口为 `src/document_engine/cli/main.py` 中的 `process_one()`。

整体流程如下：

```text
输入文件
  -> load_template_bundle()
  -> extract_raw_document()
  -> recognize_document()
  -> build_document_tree()
  -> build_render_tree()
  -> render_word()
  -> QualityChecker.check()
  -> 写出中间产物、审计日志、质量报告、run_result.json
```

单文件处理时，每次运行会创建一个时间戳输出目录，典型输出为：

- `raw_document.json`
- `recognize.json`
- `tree.json`
- `render.json`
- `render_report.json`
- `quality_report.json`
- `quality_report.html`
- `audit_log.json`
- `styled.docx`
- `run_result.json`

## 4. 代码目录结构说明

### 4.1 `src/document_engine`

这是当前包化主实现。

| 目录 | 功能 |
| --- | --- |
| `cli` | 命令行入口，负责单文件处理、批处理、模板构建命令。 |
| `input` | 不同输入格式适配器。 |
| `raw` | 原始文档事实层模型、抽取入口、序列化。 |
| `recognition` | 规则识别、AI 兜底识别和识别结果保存。 |
| `tree` | 语义文档树模型、构建、校验、恢复、序列化。 |
| `template` | 模板 profile、模板包加载、模板配置校验。 |
| `template_style` | 模板 DOCX 扫描、样式锚点检测、锚点仓库、锚点校验。 |
| `numbering` | 标题、图、表、公式编号。 |
| `caption` | 题注绑定结果提取。 |
| `reference` | 文内引用检测。 |
| `layout` | 布局操作生成。 |
| `render_tree` | 渲染树模型、构建、校验、序列化。 |
| `renderer` | Word 渲染后端和操作执行。 |
| `quality` | 质量检查和 HTML/JSON 报告。 |
| `batch` | 批处理任务和汇总。 |
| `review` | HTML 复核报告占位或辅助能力。 |
| `utils` | JSON、路径、ID、日志、错误工具。 |

### 4.2 历史兼容目录

| 目录/文件 | 功能 |
| --- | --- |
| `main.py` | 旧流水线入口，串联抽取、结构识别、树构建、渲染、后处理、PDF 导出、质量报告。 |
| `FileProcess` | DOCX 抽取、文档模式检测、PDF/Word 转换。 |
| `StructuralAnalysis` | 早期结构识别、标题规则、AI 调用、旧版 DocumentTree 构建。 |
| `RenderProcess` | 旧版 RenderTree、编号、布局、题注绑定、in-place 渲染。 |
| `FormatProcess` | 样式应用、模板样式复制、表格图片后处理、旧模板资源。 |
| `QualityProcess` | 旧版质量报告构建。 |
| `core` / `TOOLs` | 路径、日志、JSON 和通用工具函数。 |
| `templates` / `examples` | 示例模板和输入文件。 |
| `tests` | 单元测试、集成测试和模板测试。 |

## 5. 关键模块与函数说明

### 5.1 CLI 模块：`src/document_engine/cli/main.py`

#### `process_one(...)`

单文件处理主函数。它负责：

1. 创建时间戳输出目录。
2. 加载模板包。
3. 抽取原始文档。
4. 执行结构识别。
5. 构建文档树。
6. 构建渲染树。
7. 根据模式输出 Word。
8. 运行质量检查。
9. 保存中间 JSON、HTML 报告、审计日志和运行结果。
10. 如指定 `delivery`，复制最终 `styled.docx` 到交付目录。

异常处理分为两类：

- `AIRecognitionError`：AI 识别失败，写入 `ai_recognition_failed` 审计项。
- 通用异常：写入 `pipeline_failed` 审计项。

#### `build_parser()`

构造命令行参数。支持两个子命令：

- `build-template`：扫描模板并建立样式锚点仓库。
- `process`：处理单个文件或批处理目录。

#### `main(argv=None)`

CLI 入口。根据子命令分发到模板构建、批处理或单文件处理。返回值用于命令行退出码。

#### `_copy_delivery(styled_docx, delivery, source)`

将最终生成的 DOCX 复制到交付路径。如果 `delivery` 是 `.docx` 文件路径，则直接复制到该文件；否则复制为 `<原文件名>_styled.docx`。

#### `_split_csv(value)`

解析逗号分隔的语义 ID 列表，用于模板构建命令。

### 5.2 原始文档层：`src/document_engine/raw`

#### `RawItem`

统一表示一个原始文档元素，字段包括：

- `source_ref`：原始位置引用，例如 `paragraph:0`、`table:1`。
- `raw_type`：原始类型，例如 paragraph、table、image。
- `text`：文本内容。
- `content`：表格、图片等结构化内容。
- `style`：样式信息。
- `position`：位置信息。
- `metadata`：额外元数据。

#### `RawDocument`

统一表示一个输入文档的原始事实集合，包含来源路径、格式、原始项列表、元数据和审计日志。

#### `extract_raw_document(path)`

根据文件后缀选择输入适配器：

- `.docx` -> `DocxAdapter`
- `.txt` -> `TxtAdapter`
- `.md` / `.markdown` -> `MarkdownAdapter`
- `.json` -> `OcrJsonAdapter`
- `.pdf` -> `PdfAdapter`

未知格式会抛出 `UnsupportedInputError`。

#### `save_raw_document()` / `load_raw_document()`

负责 `RawDocument` 的 JSON 序列化和反序列化。

### 5.3 输入适配器：`src/document_engine/input`

#### `DocxAdapter.extract(path)`

使用 `python-docx` 读取 DOCX：

- 遍历 `document.paragraphs`，生成 paragraph 类型 `RawItem`。
- 记录段落样式、对齐、缩进、段前段后、run 数量、是否含图片、是否含公式。
- 遍历 `document.tables`，生成 table 类型 `RawItem`。
- 遍历文档关系，识别图片关系并生成 image 类型 `RawItem`。
- 写入统计元数据，包括段落数、表格数、图片数和抽取器名称。

#### `_paragraph_style(paragraph)`

提取段落样式名称、样式 ID、对齐、缩进、段前段后。

#### `_emu(value)`

将 Word 长度对象转换为整数 EMU 值。

#### `_table_content(table)`

将 Word 表格转换为二维文本数组。

#### `TxtAdapter.extract()`、`MarkdownAdapter.extract()`、`OcrJsonAdapter.extract()`、`PdfAdapter.extract()`

负责其他输入格式的轻量抽取或接口占位，输出统一的 `RawDocument`。

### 5.4 识别模块：`src/document_engine/recognition`

#### `CandidateType`

表示一个候选语义类型，包含：

- `type`：候选类型。
- `confidence`：置信度。
- `detector`：识别器来源，默认 rule。
- `level`：标题层级。
- `metadata`：题注类型等额外信息。

#### `RecognitionResult`

表示单个 `RawItem` 的识别结果，包含原始引用、文本、候选类型、最终置信度、识别器和元数据。

#### `classify_text(text, raw_type="paragraph")`

规则识别核心函数。主要逻辑：

- `raw_type == table` 时直接识别为表格。
- `raw_type == image` 时直接识别为图。
- 匹配表题、图题、公式题注。
- 匹配目录、摘要、参考文献、附录、致谢等特殊文本。
- 匹配 Markdown 标题、章节编号、数字编号等标题规则。
- 未命中时回退为正文段落。

#### `recognize_document(raw_document, recognition_mode="ai_rules")`

识别主函数。流程为：

1. 对每个 `RawItem` 执行规则识别。
2. 判断是否需要 AI 复核。
3. 当 `recognition_mode == "ai_rules"` 时调用 AI 分类。
4. 合并规则候选和 AI 候选。
5. 输出最终候选、审计日志和低置信度复核列表。

#### `_needs_ai_review(item, result)`

判断一个项目是否需要 AI 复核。触发条件包括：

- 非空 paragraph。
- 低置信度。
- 规则识别为标题或题注。
- 短文本且不像完整句子。

#### `_ai_item(item, index, result)`

构造 AI 输入对象，包含文本、字体、缩进、段落样式、是否含图/公式等上下文。

#### `_best_candidate(candidates)`

按置信度选择最佳候选。

#### `classify_with_ai(items)`

AI 兜底识别函数，调用外部 AI 服务，将需要复核的文本转换为候选类型。失败时抛出 `AIRecognitionError`。

### 5.5 文档树模块：`src/document_engine/tree`

#### `DocumentNode`

语义节点模型，主要字段包括：

- `node_id`
- `node_type`
- `parent_id`
- `children`
- `source_refs`
- `text`
- `confidence`
- `provenance`
- `metadata`

#### `DocumentTree`

语义文档树模型，保存所有节点、根节点 ID、元数据和审计日志。

#### `DocumentTree.add_node(node, parent_id)`

将节点加入树结构，同时维护父子关系。

#### `build_document_tree(recognition)`

文档树构建核心函数。主要职责：

- 初始化根节点。
- 遍历识别结果。
- 根据最佳候选确定节点类型。
- 标题节点进入标题栈，建立章节层级。
- 修复首个标题不是一级、标题跳级等问题。
- 正文、图、表、公式挂载到当前章节。
- 维护最近资源节点，用于题注绑定。
- 对无法绑定的题注记录 warning。

#### `_node_type(candidate)`

将识别类型映射为树节点类型，例如：

- `references` -> `reference`
- `abstract` / `acknowledgement` / `toc` -> `section`

#### `_make_node(...)`

根据识别结果创建 `DocumentNode`，保留 source ref、文本、置信度和 provenance。

#### `_bind_caption(tree, caption_id, target_id, caption_type)`

双向绑定题注和目标资源：

- 在题注节点 metadata 中写入 `target_node_id`。
- 在资源节点 metadata 中写入 `caption_node_id`。

#### `validate_document_tree(tree)`

检查文档树结构合法性，例如根节点、父子关系、节点引用等。

### 5.6 编号模块：`src/document_engine/numbering`

#### `NumberingEngine.number(tree)`

生成所有需要编号节点的编号表。支持：

- 标题编号：按标题层级递增，例如 `1`、`1.1`、`1.1.1`。
- 图、表、公式编号：按章计数，例如 `1-1`、`1-2`。

#### `_walk(tree, node_id, counters, numbers)`

深度遍历文档树并维护计数器。

#### `_format_heading(level, value)`

根据模板配置的 `heading_formats` 格式化标题编号。

#### `_format_asset(kind, value)`

根据模板配置的 `asset_formats` 格式化图、表、公式编号。

#### `to_chinese_number(value)`

将数字转换为中文数字，供编号样式扩展使用。

### 5.7 题注与引用模块

#### `CaptionEngine.bind(tree)`

从 `DocumentTree` 中提取已经绑定的题注关系，输出 `caption_library`。

#### `ReferenceEngine.detect(tree)`

扫描正文节点中的引用模式，生成引用列表。当前实现主要是正则检测，复杂的 REF/PAGEREF 字段解析仍属于后续扩展方向。

### 5.8 布局模块：`src/document_engine/layout`

#### `RenderOperation`

渲染操作模型，字段包括：

- `operation`
- `source_refs`
- `value`
- `node_id`

#### `LayoutEngine.operations_for(node_id, node_type, level, source_refs)`

根据模板布局配置为节点生成操作：

- 一级标题前分页。
- 标题与后续段落保持同页。
- 题注与资源保持同页。
- 图居中和按页面宽度缩放。
- 表格应用样式。
- 表格重复标题行。

这些操作会进入 `RenderTree`，由具体渲染后端执行或标记为 unsupported。

### 5.9 渲染树模块：`src/document_engine/render_tree`

#### `RenderNode`

渲染节点模型，包含：

- 节点 ID 和类型。
- 原始引用。
- 内容。
- 渲染信息，例如样式、显示文本、编号。
- 布局信息。
- 渲染操作。
- 子节点。

#### `RenderTree`

渲染计划模型，包含模板摘要、编号库、题注库、引用列表、节点表和审计日志。

#### `build_render_tree(document_tree, template_profile, anchor_mapping=None)`

渲染树构建核心函数。流程为：

1. 校验 `DocumentTree`。
2. 调用 `NumberingEngine` 生成编号。
3. 调用 `CaptionEngine` 提取题注绑定。
4. 调用 `ReferenceEngine` 检测引用。
5. 遍历文档树。
6. 根据节点类型和层级计算 style key。
7. 根据模板 profile 或锚点映射选择样式。
8. 生成显示文本。
9. 生成基础操作和布局操作。
10. 写入 `RenderNode`。
11. 对缺失样式写入审计日志。

#### `_style_key(node_type, level, metadata)`

将节点类型映射为模板逻辑样式键，例如：

- heading level 1 -> `heading.level_1`
- paragraph -> `paragraph.normal`
- figure caption -> `caption.figure`
- table -> `table.normal`

#### `_style_for_node(...)`

优先使用模板锚点仓库的样式候选；没有锚点时使用 `TemplateProfile.style_for()`。

#### `_display_text(node_type, text, number)`

将编号合并到标题或题注文本中。

#### `_base_operations(...)`

为标题、题注、正文等节点生成基础渲染操作。

#### `validate_render_tree(render_tree)`

校验渲染树结构、节点引用和必要字段。

### 5.10 模板模块：`src/document_engine/template`

#### `TemplateProfile`

模板配置模型，包含：

- `styles`
- `numbering`
- `layout`
- `toc`
- `header_footer`
- `validation_rules`

#### `TemplateBundle`

模板加载后的组合对象，包含：

- `profile`
- `template_docx`
- `style_mapping`
- `reflection`
- `source_type`
- `source_path`
- `template_uid`
- `anchor_mapping`
- `anchor_mapping_path`
- `validation_report_path`

#### `load_template_bundle(path=None, template_type="auto", ...)`

模板加载主函数。逻辑：

- 未传 path 时加载默认模板目录 `FormatProcess/tamplates`。
- `template-uid` 或 `tpl_...` 时从模板仓库加载。
- `auto` 时目录按 DOCX 模板包处理，文件按 JSON profile 处理。
- 根据类型分发到 `_load_docx_bundle()` 或 `_load_json_profile()`。

#### `_load_docx_bundle(source, template_repository)`

加载 DOCX 模板包：

- 查找 `template.docx` 或 `tamplate.docx`。
- 读取 `styles.json`、`reflection.json`、`template_profile.json`。
- 兼容旧格式样式映射。
- 填充默认模板配置。
- 尝试构建模板锚点并挂载到 `TemplateBundle`。

#### `_load_json_profile(source)`

读取并校验单文件 JSON 模板 profile。

#### `normalize_legacy_styles_json(data)`

将旧版 `styles.json` 中的样式映射转换为当前逻辑样式键。

#### `_fill_profile_defaults(data)`

为缺失的模板字段补默认值，例如编号、布局、目录、页眉页脚和校验规则。

#### `validate_template_profile(profile)`

检查模板 profile 中必需的样式和规则是否完整。

### 5.11 模板样式锚点模块：`src/document_engine/template_style`

#### `DocxLightScanner.scan(template_path)`

轻量扫描模板 DOCX，提取：

- 段落样本。
- 表格单元格段落。
- 样式列表。
- 模板基础信息。

它只读取模板事实，不执行渲染。

#### `AnchorDetector.detect(scan, required_semantic_ids, anchor_hints=None)`

根据扫描结果检测语义锚点。检测策略包括：

- 显式 marker。
- 锚点表。
- 用户 hint。
- 规则推断。

#### `StyleAnchor`

表示一个语义样式锚点，包括 semantic id、样式名、样式 ID、来源、置信度和定位信息。

#### `StyleAnchorMapping`

模板锚点映射集合，支持保存、加载和提取所有样式候选。

#### `AnchorValidator.validate(mapping, scan)`

校验锚点是否存在、样式是否存在、是否覆盖必需语义 ID。

#### `TemplateRepository`

模板锚点仓库，负责：

- 计算模板 UID。
- 管理 package 目录。
- 保存 mapping、validation report、scan summary 和源 DOCX。
- 维护仓库索引。

#### `TemplateAnchorBuilder.build(...)`

模板锚点构建主流程：

1. 标准化必需语义 ID。
2. 计算模板 SHA256。
3. 生成稳定 `template_uid`。
4. 如缓存存在且未 force，则直接加载。
5. 扫描模板。
6. 检测锚点。
7. 校验锚点。
8. 保存仓库包。
9. 返回构建结果。

#### `build_template_anchors(...)`

对外简化函数，用于 CLI 和模板加载逻辑调用。

### 5.12 渲染模块：`src/document_engine/renderer`

#### `render_word(render_tree, output_docx, mode="inplace", input_docx=None, template_bundle=None)`

Word 渲染统一入口：

- `mode == "inplace"` 且传入原 DOCX 时，使用 `DocxInPlaceRenderer`。
- 其他情况使用 `DocxRebuildRenderer`。

#### `DocxInPlaceRenderer.render(...)`

in-place 渲染流程：

1. 复制原始 DOCX 到输出路径。
2. 如模板来源为 DOCX 包或模板仓库，复制模板样式到目标文档。
3. 用 `python-docx` 打开目标文档。
4. 建立 `paragraph:index` 和 `table:index` 到 Word 对象的索引。
5. 前序遍历 `RenderTree`。
6. 执行每个 `RenderOperation`。
7. 保存目标 DOCX。
8. 返回 render report。

#### `DocxRebuildRenderer.render(...)`

rebuild 渲染流程：

1. 创建新的 Word 文档。
2. 前序遍历渲染树。
3. 标题、正文、题注写入段落。
4. 表格写入占位表格。
5. 图和公式写入占位段落。
6. 保存文档。
7. 从模板 DOCX 复制样式。
8. 返回 render report。

#### `execute_operation(operation, indexes)`

渲染操作执行器。当前支持：

- `set_text`
- `apply_paragraph_style`
- `clear_direct_formatting`
- `set_keep_with_next`
- `set_keep_together`
- `set_page_break_before`
- `center_image`
- `apply_table_style`

当前标记为 reserved/unsupported 的操作包括：

- `insert_toc`
- `insert_field`
- `insert_header`
- `insert_footer`
- `set_numbering`
- `set_caption_text`
- `resize_image`
- `repeat_table_header`

#### `_resolve(source_refs, indexes)`

根据 `source_refs` 在 Word 对象索引中找到目标段落或表格。

#### `_resolve_style(target, requested)`

解析逗号分隔的候选样式名，并尝试应用到目标对象。

#### `copy_template_styles_into_docx(...)`

将模板 DOCX 中的样式复制到输出文档。该函数是模板样式落地的关键支撑。

### 5.13 质量模块：`src/document_engine/quality`

#### `QualityIssue`

表示单个质量问题，包含问题 ID、严重级别、节点、源引用、消息、建议、是否阻塞和元数据。

#### `QualityChecker.check(...)`

质量检查主函数。检查范围包括：

- `DocumentTree` 合法性。
- `RenderTree` 合法性。
- 模板 profile 缺失项。
- 文档树和渲染树审计日志。
- 低置信度识别。
- 图、表、公式缺少题注。
- 样式复制失败或部分失败。
- 渲染操作失败或 unsupported。

返回结果包含：

- `status`：`passed`、`review_required` 或 `blocked`。
- `blocking_issue_count`
- `issue_count`
- `issues`
- `metrics`

#### `write_quality_report(report, json_path, html_path=None)`

写出 JSON 质量报告，并可生成 HTML 报告。

#### `render_quality_html(report)`

将质量报告渲染为 HTML，方便人工查看。

### 5.14 批处理模块：`src/document_engine/batch`

#### `process_batch(input_dir, template, output_dir, ...)`

批量处理目录中的文档文件，逐个调用主处理流程，并汇总成功、失败和警告数量。

#### `BatchTask`

批处理任务数据结构，用于描述单个任务输入、模板和输出等信息。

### 5.15 工具模块：`src/document_engine/utils`

#### `ensure_dir(path)`

确保目录存在。

#### `safe_stem(path)`

生成安全的文件名 stem。

#### `timestamped_run_dir(output_root, input_path)`

根据输入文件名和时间戳创建本次运行目录。

#### `new_id(prefix)` / `reset_ids()`

为文档树和渲染树生成稳定递增 ID，构建新树前会重置计数器。

#### `to_json_file(data, path)` / `from_json_file(path, model=None)`

JSON 读写工具，支持 dataclass 对象的默认序列化。

#### `get_logger(name)`

获取项目日志对象。

#### `DocumentEngineError`、`UnsupportedInputError`、`ValidationError`

项目统一异常基类和常见错误类型。

## 6. 历史兼容流水线说明

根目录 `main.py` 提供旧版流水线，整体流程为：

```text
process_document()
  -> recognize_document()
  -> build_document_tree_from_file()
  -> build_render_tree_from_file()
  -> render_to_docx()
  -> StyleApplier fallback
  -> DocumentPostProcessor
  -> PDFConverter
  -> build_quality_report_from_files()
```

### 6.1 `main.py`

#### `PipelineOptions`

旧流水线配置项，包括输出目录、渲染 profile、模板 DOCX、是否使用 AI、是否导出 PDF、渲染失败是否继续。

#### `PipelineResult`

旧流水线结果对象，包括输入文件、运行目录、状态、开始结束时间、产物路径和错误列表。

#### `process_document(file_path, output_json_path)`

使用 `FileProcess.DocxExtractor` 抽取 DOCX 快照，检测文档模式，并写出 JSON。

#### `recognize_document(file_path, output_json_file, use_ai=False)`

调用 `StructuralAnalysis.structuralmatch` 执行旧版结构识别。

#### `run_pipeline(inputfilepath, options=None)`

旧版单文件主流程，串联抽取、识别、树构建、渲染、后处理、PDF 导出、质量报告和审计日志。

#### `run_batch(input_dir, options)`

遍历目录内 `.docx` 文件并逐个调用旧版 `run_pipeline()`。

#### `write_batch_summary(results, output_path)`

汇总旧版批处理结果。

### 6.2 `FileProcess`

#### `DocxExtractor`

旧版 DOCX 抽取器，使用上下文管理器打开文档并提取：

- 段落。
- 表格。
- 图片。
- 元数据。

#### `DocumentSnapshot`

旧版原始快照模型，包含段落、表格、图片、公式、元数据等。

#### `DocumentModeDetector.detect(snapshot)`

根据抽取结果判断文档模式。

#### `PDFConverter`

基于 Word COM 的 DOCX/PDF 双向转换器，支持：

- `docx_to_pdf()`
- `pdf_to_docx()`
- `convert()`
- `batch_convert()`

该能力依赖 Windows 和 `pywin32`。

### 6.3 `StructuralAnalysis`

#### `structuralmatch(input_json_file, output_json_file, decider=None)`

旧版结构识别主函数，结合规则结果、AI 结果和决策器，输出识别 JSON。

#### `rule_only_decider(...)`

纯规则决策器，用于不启用 AI 的场景。

#### `hybrid_ai_decider(...)`

规则和 AI 混合决策器。

#### `HeadingRecognizer`

组合多个标题规则识别标题层级。

#### `ParagraphClassifier`

识别标题、图题、表题和普通段落。

#### `build_document_tree_from_file(...)`

从旧识别 JSON 构建旧版 DocumentTree 文件。

### 6.4 `RenderProcess`

#### `build_render_tree_from_file(...)`

从旧版 `tree.json` 和模板 profile 构建旧版 `render.json`。

#### `number_document(...)`

生成旧版标题、图、表、公式编号。

#### `bind_captions(...)`

绑定旧版题注和资源节点。

#### `build_layout_operations(...)`

生成旧版布局操作。

#### `InPlaceWordRenderer.render(...)`

旧版 in-place DOCX 渲染器。

#### `execute_operation(...)`

旧版渲染操作执行器。

#### `legacy_mapping_from_render_tree(...)`

将 RenderTree 转换为旧 `StyleApplier` 可用的段落样式映射。

### 6.5 `FormatProcess`

#### `StyleApplier`

旧版样式应用器，支持：

- 复制模板样式。
- 对段落应用样式。
- 对表格和图片执行格式入口。
- 保存并清理 Word 文档。

#### `DocumentPostProcessor`

渲染后的后处理器，负责：

- 按 preset 格式化表格。
- 按 preset 格式化图片。
- 设置边框、底纹、单元格边距、图片居中等。

#### `style_resolver`

负责语义类型与候选样式名之间的转换和解析。

### 6.6 `QualityProcess`

#### `build_quality_report_from_files(...)`

从旧版流水线产物读取 JSON 并生成质量报告。

#### `build_quality_report(...)`

检查产物是否存在、树是否合法、渲染结果是否有失败、是否存在低置信度识别和未绑定题注等问题。

#### `write_quality_report(...)`

写出 JSON 和 HTML 报告。

## 7. 端到端处理流程详解

### 7.1 单文件处理

1. 用户执行：

```powershell
python -m document_engine.cli.main process --input examples/input/demo.docx --output output --mode inplace
```

2. CLI 解析参数并调用 `process_one()`。

3. `timestamped_run_dir()` 创建输出目录。

4. `load_template_bundle()` 加载模板：

- 默认使用 `FormatProcess/tamplates`。
- 如果是 DOCX 模板包，则读取模板 DOCX 和 JSON 配置。
- 同时尝试建立或复用模板锚点。

5. `extract_raw_document()` 根据输入后缀选择适配器。

6. `DocxAdapter.extract()` 读取 DOCX 段落、表格、图片关系，生成 `RawDocument`。

7. `recognize_document()` 识别每个 `RawItem` 的语义类型。

8. `build_document_tree()` 将扁平识别结果组织成章节树。

9. `build_render_tree()` 根据模板、编号、题注、引用和布局生成渲染计划。

10. `render_word()` 选择渲染器：

- DOCX + inplace -> `DocxInPlaceRenderer`。
- 非 DOCX 或 rebuild -> `DocxRebuildRenderer`。

11. 渲染器执行 `RenderOperation` 并生成 `render_report`。

12. `QualityChecker.check()` 生成质量报告。

13. 保存所有中间产物与 `run_result.json`。

### 7.2 模板构建流程

1. 用户执行：

```powershell
python -m document_engine.cli.main build-template --template FormatProcess/tamplates/tamplate.docx --repository template_repository
```

2. CLI 调用 `build_template_anchors()`。

3. `TemplateAnchorBuilder.build()` 计算模板 hash 和 UID。

4. 如仓库已有同一模板和同一语义契约的 mapping，则直接复用缓存。

5. `DocxLightScanner.scan()` 扫描模板。

6. `AnchorDetector.detect()` 检测必需语义锚点。

7. `AnchorValidator.validate()` 校验锚点。

8. `TemplateRepository.save_package()` 保存仓库包。

### 7.3 批处理流程

1. 用户执行 `process --batch`。
2. CLI 调用 `process_batch()`。
3. 批处理模块遍历输入目录。
4. 对每个文档调用 `process_one()`。
5. 最后生成批处理汇总 JSON。

## 8. 数据模型流转

### 8.1 RawDocument

原始事实层，尽量保留输入文档事实，不做过多语义判断。

```text
RawDocument
  -> RawItem(paragraph)
  -> RawItem(table)
  -> RawItem(image)
```

### 8.2 Recognition

识别层，给每个原始项附加语义候选。

```text
RawItem
  -> RecognitionResult
      -> candidate_types
      -> final_candidate
      -> confidence
```

### 8.3 DocumentTree

语义结构层，表示文档真实章节和内容组织。

```text
document
  -> heading
      -> paragraph
      -> table
      -> caption
```

### 8.4 RenderTree

渲染执行计划层，将语义节点转换成可执行操作。

```text
RenderNode
  -> render.style
  -> render.display_text
  -> layout
  -> operations[]
```

### 8.5 Reports

报告层记录处理状态、质量问题和人工复核入口。

```text
render_report.json
quality_report.json
quality_report.html
audit_log.json
run_result.json
```

## 9. 测试覆盖说明

当前测试主要覆盖：

- RawDocument 序列化。
- 标题规则识别。
- 题注规则识别。
- DocumentTree 构建与校验。
- NumberingEngine。
- TemplateProfile 加载和旧模板兼容。
- RenderTree 生成。
- QualityChecker。
- DOCX 端到端流程。
- 模板样式锚点扫描、检测、校验、缓存。
- 样式复制 fallback 的结构化报告。

测试文件主要位于：

- `tests/unit/test_document_engine_core.py`
- `tests/unit/test_template_style_modules.py`
- `tests/integration/test_docx_pipeline.py`
- `tests/test_tree_render_quality.py`

## 10. 当前实现限制和风险

### 10.1 部分中文字符串存在编码异常

当前代码中可以看到一些中文正则、默认编号格式和字符串出现乱码形态，例如 `鍥`、`琛` 等。这可能来自早期文件编码或终端解码问题。若这些字符串实际写入源文件就是乱码，会影响中文标题、图题、表题、参考文献等规则识别。

建议后续统一源文件编码为 UTF-8，并补充中文规则测试。

### 10.2 PDF 能力仍偏占位

主包中 `PdfAdapter` 和 PDF 输出接口已经存在，但高保真 PDF 解析、PDF 到 DOCX 结构还原、PDF 输出后端仍未完整实现。

### 10.3 Word 高级能力尚未完全落地

当前 `python-docx` 后端对以下能力支持有限：

- 自动目录 TOC。
- Word 域和交叉引用。
- 页眉页脚。
- 图片精确定位和缩放。
- 复杂表格跨页控制。
- 表头重复。
- 公式对象高保真处理。

相关操作已经在 `RenderOperation` 层保留接口，但执行器会返回 unsupported。

### 10.4 in-place 模式依赖 source_ref 稳定性

in-place 渲染通过 `paragraph:index`、`table:index` 定位原文对象。如果抽取顺序和渲染执行顺序不一致，或 DOCX 中存在复杂嵌套结构，可能导致定位不准。

### 10.5 AI 默认模式存在外部依赖

默认识别模式是 `ai_rules`。如果 API key 缺失或外部服务异常，主流程可能失败。纯本地运行时应显式使用 `--recognition-mode rules`。

### 10.6 新旧流水线并存

项目同时保留旧版顶层模块和新版 `src/document_engine` 包。功能上存在重叠，例如：

- 两套 Raw/Tree/Render 模型。
- 两套质量检查。
- 两套渲染执行。
- 两套工具函数。

这有利于兼容历史功能，但也会增加维护成本。后续建议逐步明确弃用边界，将仍有价值的旧能力迁移到主包。

## 11. 后续优化建议

1. 统一中文编码和规则文本，修复乱码正则和默认编号格式。
2. 明确主入口为 `src/document_engine/cli/main.py`，将根目录 `main.py` 标记为 legacy。
3. 为 `PdfAdapter`、`ReferenceEngine`、Word 域操作补充真实实现或明确 unsupported 报告。
4. 将旧版 `FormatProcess.DocumentPostProcessor` 中成熟的表格/图片后处理能力迁移到新版 renderer。
5. 加强 source_ref 体系，支持段落、表格、图片、公式、页眉页脚、脚注、文本框等复杂对象。
6. 为模板锚点仓库增加命令行查看、校验和清理能力。
7. 为 `quality_report.html` 增加可点击定位信息，方便人工复核。
8. 增加大文档性能测试，例如 100 页、300 页、1000 页基准。

## 12. 总结

本项目已经形成了较清晰的企业文档处理架构：以 `RawDocument` 保存原始事实，以 `Recognition` 保存语义判断，以 `DocumentTree` 保存结构事实，以 `RenderTree` 保存执行计划，再由 Word 渲染器和质量检查器完成输出闭环。

当前代码的核心价值在于分层明确、产物可追踪、模板能力可扩展、质量报告可审计。主要短板集中在中文编码一致性、Word 高级对象支持、PDF 高保真解析和新旧代码收敛上。整体上，项目已经具备 DOCX 自动识别、结构化、套模板排版和报告输出的基础闭环，适合继续沿主包 `src/document_engine` 演进。
