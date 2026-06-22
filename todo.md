你现在接手一个已有 Python 项目。这个项目的终极目标不是普通 Word 排版脚本，而是一个“企业级智能文档结构恢复与自动排版引擎”，本质是文档编译器。

请你完整阅读并严格遵守仓库中的 project_target.md。该文件是最高优先级需求文档，里面定义了产品最终形态、模块架构、输入输出、中间层、验收标准和商业级目标。

我已经完成了部分代码，但项目尚未完整闭环。你的任务不是只给建议、不是只写计划，而是实际审计现有代码、补齐缺失模块、重构不合理部分，并尽最大努力把项目推进到可运行、可测试、可持续扩展的完整工程状态。

==================================================
一、最高目标
==================================================

请把项目实现为如下流水线：

DOCX / TXT / Markdown / PDF / OCR JSON
↓
Input Adapter
↓
RawDocument
↓
Structure Recognition
↓
DocumentTree
↓
Structure Recovery / Validation
↓
Template Profile Center
↓
Numbering / Caption / Reference / Layout
↓
RenderTree
↓
Word Renderer / PDF Compiler
↓
quality_report / audit_log / styled.docx / styled.pdf

其中 DOCX 是第一优先级输入，必须尽量完整支持。
TXT / Markdown 可以作为轻量输入先完成。
PDF / OCR 可以先设计接口和基础实现，允许分阶段增强。

==================================================
二、工作原则
==================================================

1. 不要只输出方案，必须实际修改代码。
2. 不要推翻现有项目，先审计现有结构，保留可用代码，再重构。
3. 不要只做 MVP，但可以按照“先打通主链路，再补齐企业级能力”的方式推进。
4. 所有核心模块必须有清晰边界，避免写成一个大脚本。
5. 所有中间产物必须可以保存为 JSON，并且可以重新加载。
6. 原始文档内容不得被 AI 或程序擅自改写。
7. DocumentTree 是结构事实层，RenderTree 是渲染执行计划层，二者必须解耦。
8. 模板规则、编号规则、布局规则不得硬编码，必须配置化。
9. 所有失败、警告、低置信度节点必须进入报告。
10. 每完成一个阶段，都要保证项目仍然可以运行，并补充必要测试。

==================================================
三、你首先要做的事
==================================================

请按顺序执行：

1. 阅读 project_target.md。
2. 扫描整个仓库结构。
3. 找出当前已经完成的模块、半成品模块、缺失模块、设计不合理模块。
4. 生成一份 docs/current_code_audit.md，内容包括：
   - 当前项目目录结构
   - 已完成能力
   - 可复用代码
   - 主要问题
   - 与 project_target.md 的差距
   - 下一步实现顺序
5. 在 docs/implementation_plan.md 中写出工程级实施计划。
6. 然后开始实际修改代码，不要停留在计划阶段。

==================================================
四、必须补齐的核心模块
==================================================

请根据现有代码情况，逐步补齐以下模块。如果已有类似模块，请重构合并，不要重复造轮子。

建议目标目录结构如下，可以结合现有项目调整：

src/
  document_engine/
    input/
      docx_adapter.py
      txt_adapter.py
      markdown_adapter.py
      pdf_adapter.py
      ocr_adapter.py

    raw/
      schema.py
      extractor.py
      serializer.py

    recognition/
      rules.py
      classifier.py
      llm_fallback.py
      recognizer.py

    tree/
      schema.py
      builder.py
      recovery.py
      validator.py
      serializer.py

    template/
      profile.py
      loader.py
      validator.py
      default_profiles/

    numbering/
      engine.py
      chinese_number.py

    caption/
      engine.py
      binder.py

    reference/
      engine.py
      resolver.py

    layout/
      engine.py
      operations.py

    render_tree/
      schema.py
      builder.py
      validator.py
      serializer.py

    renderer/
      word_renderer.py
      operation_executor.py
      docx_inplace_renderer.py
      docx_rebuild_renderer.py
      pdf_compiler.py

    quality/
      checker.py
      report.py

    review/
      html_report.py

    batch/
      processor.py
      task.py

    cli/
      main.py

    utils/
      ids.py
      json_io.py
      logging.py
      errors.py
      file_utils.py

tests/
  unit/
  integration/
  fixtures/

docs/
  current_code_audit.md
  implementation_plan.md
  architecture.md
  usage.md
  template_profile_spec.md

examples/
  input/
  templates/
  output/

==================================================
五、核心数据结构要求
==================================================

请优先实现稳定的数据模型，建议使用 pydantic 或 dataclasses。

必须至少支持：

1. RawDocument

包括：
- ParagraphRaw
- TableRaw
- ImageRaw
- FormulaRaw
- HeaderRaw
- FooterRaw
- PageBreakRaw
- SectionBreakRaw
- BookmarkRaw
- FieldRaw

每个 Raw 对象必须有：
- source_ref
- raw_type
- text 或 content
- style 信息
- position 信息，如果可获取
- metadata

2. DocumentTree

必须支持节点：
- DocumentNode
- SectionNode
- HeadingNode
- ParagraphNode
- ListNode
- FigureNode
- CaptionNode
- TableNode
- FormulaNode
- ReferenceNode
- AppendixNode
- HeaderNode
- FooterNode
- PageBreakNode
- SectionBreakNode

每个节点必须有：
- node_id
- node_type
- parent_id
- children
- source_refs
- text
- confidence
- provenance
- metadata

3. RenderTree

每个 RenderNode 必须有：
- node_id
- node_type
- source_refs
- content
- render
- layout
- operations

RenderOperation 至少支持：
- set_text
- apply_paragraph_style
- clear_direct_formatting
- set_numbering
- set_caption_text
- set_page_break_before
- set_keep_with_next
- set_keep_together
- resize_image
- center_image
- apply_table_style
- repeat_table_header
- insert_toc
- insert_field
- insert_header
- insert_footer

==================================================
六、DOCX 主链路必须优先完成
==================================================

第一优先级是打通 DOCX 输入到 DOCX 输出的闭环。

必须实现：

1. 读取 input.docx。
2. 提取 RawDocument。
3. 识别标题、正文、图题、表题、表格、图片、公式候选。
4. 构建 DocumentTree。
5. 根据 template_profile.json 生成 RenderTree。
6. 执行编号、题注、布局规则。
7. 生成 styled.docx。
8. 输出：
   - raw_document.json
   - recognize.json
   - tree.json
   - render.json
   - render_report.json
   - quality_report.json
   - audit_log.json

如果 Word COM 可用，可以作为高级渲染后端。
如果当前环境没有 Word COM，必须保留 OOXML / python-docx fallback。
不要让项目只能在某一种环境下运行。

==================================================
七、识别规则要求
==================================================

Structure Recognition Engine 至少实现规则识别：

标题：
- 第一章
- 第1章
- 一、二、三、
- 1
- 1.1
- 1.1.1
- （一）
- 1）
- 1)

图题：
- 图1-1
- 图 1-1
- 图1.1
- Figure 1
- Fig. 1

表题：
- 表1-1
- 表 1-1
- 表1.1
- Table 1

公式：
- （1-1）
- (1-1)

特殊区域：
- 目录
- 参考文献
- 附录
- 致谢
- 摘要

每个识别结果必须包含：
- source_ref
- candidate_types
- confidence
- detector

低置信度节点必须进入 review list。

==================================================
八、DocumentTree 构建要求
==================================================

DocumentTree Builder 必须支持：

1. 按标题层级建立章节树。
2. Heading2 挂载到最近的 Heading1 下。
3. Heading3 挂载到最近的 Heading2 下。
4. 修复非法层级跳变。
5. 将正文挂到最近章节下。
6. 将图、表、公式挂到最近章节下。
7. caption 与最近目标对象绑定。
8. 识别参考文献区。
9. 识别附录区。
10. 所有节点可追溯到 source_ref。

必须有 tree validator，检查：
- node_id 唯一
- parent_id 合法
- 无循环
- 无非法跳级
- source_refs 可追踪
- caption target 合法

==================================================
九、模板系统要求
==================================================

模板不得硬编码。

请实现 Template Profile Center，支持加载：

template_profile.json
styles.json
numbering.json
layout.json
toc.json
header_footer.json
validation_rules.json

至少提供一个 examples/templates/default_template_profile.json。

必须支持逻辑节点到 Word 样式映射，例如：

heading.level_1 -> 标题 1
heading.level_2 -> 标题 2
paragraph.normal -> 正文
caption.figure -> 图题
caption.table -> 表题

如果模板样式缺失，不能静默失败，必须写入 render_report 和 quality_report。

==================================================
十、编号、题注、引用、布局
==================================================

必须实现：

1. NumberingEngine
- 标题编号
- 图编号
- 表编号
- 公式编号
- 按章节重置
- 中文章节编号
- 自定义格式

2. CaptionEngine
- 图题绑定
- 表题绑定
- 公式编号绑定
- caption 编号继承
- caption 与目标对象不得分页分离的布局操作

3. ReferenceEngine
- 先实现静态引用检测
- 后续预留 Word REF / SEQ / PAGEREF 域接口
- 失效引用必须进入 quality_report

4. LayoutEngine
- 一级标题前分页
- 标题 keep_with_next
- 图片居中
- 图片超宽缩放
- 表格样式
- 表头重复
- 图题与图片绑定
- 表题与表格绑定
- 目录插入操作

==================================================
十一、Word Renderer 要求
==================================================

请实现两个渲染模式：

1. InPlace Renderer
基于原 DOCX 修改，优先用于 DOCX 输入。
要求：
- 保留原图片
- 保留原表格
- 尽量保留原公式
- 根据 source_refs 找回原文位置
- 执行 RenderOperation

2. Rebuild Renderer
从 RenderTree 新建 Word。
要求：
- 支持 TXT / Markdown / OCR 输入
- 使用模板样式
- 结构干净
- 先支持标题、正文、表格、图片占位、题注

渲染器必须输出 render_report.json，记录：
- 成功操作
- 失败操作
- 跳过操作
- unsupported 操作
- 异常信息
- node_id
- source_ref

==================================================
十二、质量检查要求
==================================================

Quality Check Engine 必须检查：

- 标题层级是否跳变
- 标题样式是否正确
- 图编号是否连续
- 表编号是否连续
- 公式编号是否连续
- caption 是否缺失
- caption 是否绑定错误
- 目录是否存在
- 图目录是否完整
- 表目录是否完整
- 交叉引用是否失效
- 图片是否超宽
- 表格是否可能超页
- 页眉页脚是否缺失
- 是否存在空白页异常风险

输出：
- quality_report.json
- quality_report.html

每个问题必须包含：
- issue_id
- severity
- node_id
- source_ref
- message
- suggestion

严重问题必须标记为 blocking。

==================================================
十三、CLI 和批处理要求
==================================================

请实现命令行入口，例如：

python -m document_engine.cli.main process \
  --input examples/input/demo.docx \
  --template examples/templates/default \
  --output examples/output/demo_result \
  --mode inplace

支持参数：
- --input
- --template
- --output
- --mode inplace/rebuild
- --output-docx
- --output-pdf
- --save-intermediate
- --enable-review
- --batch
- --debug

批处理要求：
- 支持输入文件夹
- 单个文件失败不影响整体任务
- 每个文档独立输出报告
- 生成 batch_summary.json

==================================================
十四、测试要求
==================================================

必须补充 pytest 测试。

至少包括：

1. RawDocument 序列化测试
2. Heading 规则识别测试
3. Caption 规则识别测试
4. DocumentTree 构建测试
5. Tree Validator 测试
6. NumberingEngine 测试
7. TemplateProfile 加载测试
8. RenderTree 生成测试
9. QualityChecker 测试
10. DOCX 端到端集成测试

请创建最小测试样例，不依赖大型外部文件。

测试命令：

pytest

必须保证测试可以运行。
如果部分高级功能暂时无法在当前环境测试，请使用合理 mock，并在文档中说明。

==================================================
十五、文档要求
==================================================

请补充或更新：

docs/architecture.md
docs/usage.md
docs/template_profile_spec.md
docs/development_roadmap.md

README.md 必须包含：
- 项目定位
- 安装方式
- 快速开始
- CLI 示例
- 输入输出说明
- 中间产物说明
- 模板配置说明
- 测试方式
- 当前支持能力
- 未完成能力和后续计划

==================================================
十六、验收标准
==================================================

请最终保证：

1. 项目可以安装依赖。
2. pytest 可以运行。
3. 示例 DOCX 可以走通：
   input.docx -> raw_document.json -> tree.json -> render.json -> styled.docx -> quality_report.json
4. 所有核心中间产物都能保存。
5. 所有核心中间产物都能重新加载。
6. 样式缺失、节点异常、caption 缺失、引用失效等问题能进入报告。
7. 代码结构清晰，模块边界明确。
8. 不再依赖临时脚本作为主流程。
9. README 可以指导新开发者运行项目。
10. 当前未完全实现的商业级功能必须有接口、占位、报告说明和 roadmap，不能假装已经完成。

==================================================
十七、重要限制
==================================================

不要做这些事：

1. 不要把所有逻辑堆在一个文件里。
2. 不要绕过 DocumentTree，直接从识别结果渲染 Word。
3. 不要让 RenderTree 反向依赖 Recognition。
4. 不要在代码中硬编码企业模板规则。
5. 不要静默吞掉异常。
6. 不要修改原始文档内容。
7. 不要删除现有可用代码，除非确认已经被更好的实现替代。
8. 不要只写 TODO，不写实现。
9. 不要声称完成了没有测试过的功能。
10. 不要为了通过测试而写假逻辑。

==================================================
十八、执行方式
==================================================

请你现在开始：

第一步：审计仓库和 project_target.md。
第二步：输出当前代码差距分析。
第三步：制定 implementation_plan.md。
第四步：实际修改代码。
第五步：运行测试。
第六步：修复失败。
第七步：更新 README 和 docs。
第八步：给出最终完成报告，说明：
- 修改了哪些文件
- 完成了哪些模块
- 哪些测试通过
- 如何运行
- 当前能力边界
- 下一阶段建议

请尽可能一次性完成，不要只停留在规划层面。