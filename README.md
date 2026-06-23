# Enterprise Document Engine

企业级智能文档结构恢复与自动排版引擎。项目目标不是简单套 Word 样式，而是把 DOCX/TXT/Markdown/PDF/OCR 输入编译为可追踪的结构事实层和渲染执行计划，再生成标准化 Word/PDF 与质量报告。

## 安装

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e .[dev]
```

当前测试环境已验证 Python 3.9 可运行。

## 快速开始

```powershell
python -m document_engine.cli.main process `
  --input examples/input/demo.docx `
  --output output `
  --mode inplace
```

默认识别模式是 `AI + 规则`。如果 AI API key 缺失或调用失败，任务会直接失败并写入 `audit_log.json` / `run_result.json`。需要显式纯规则模式时：

```powershell
$env:PYTHONPATH='src'
python -m document_engine.cli.main process `
  --input examples/input/demo.docx `
  --output output `
  --mode inplace `
  --recognition-mode rules
```

## 输入输出

当前输入：

- DOCX: 主要输入，使用 `python-docx` fallback。
- TXT / Markdown: 轻量文本输入。
- OCR JSON: 轻量文本块输入。
- PDF: 已有接口和审计占位，完整解析在 roadmap 中。

`--output` 是输出根目录。每次运行都会创建独立运行目录：

```text
<output_root>/<input_stem>_<YYYYMMDD_HHMMSS>/
```

每次运行输出：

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

## 中间产物

- `RawDocument`: 原始事实层，保存段落、表格、图片、公式候选、样式、位置和 metadata。
- `DocumentTree`: 结构事实层，保存标题、正文、图表、题注、引用、章节归属和 source refs。
- `RenderTree`: 执行计划层，保存模板样式、编号、布局和 RenderOperation。

所有核心中间产物都可保存为 JSON，并可重新加载。

## 模板配置

默认 DOCX 模板包固定为：

- `FormatProcess/tamplates/tamplate.docx`
- `FormatProcess/tamplates/styles.json`
- `FormatProcess/tamplates/reflection.json`

如果该目录未来存在 `template.docx`，优先使用 `template.docx`；否则保持兼容使用现有 `tamplate.docx`。不移动、不重命名旧目录。

模板输入支持两种：

- DOCX 模板包：目录输入，使用模板 DOCX 复制样式，并读取相关 JSON。
- JSON profile：单个完整 JSON 文件，不复制 Word 样式，只定义逻辑映射和规则。

JSON profile 顶层字段包括：

- `styles`
- `numbering`
- `layout`
- `toc`
- `header_footer`
- `validation_rules`

缺失样式不会静默失败，会进入 `render_report.json` 和 `quality_report.json`。

### 模板样式锚点仓库

企业级模板可先构建样式锚点仓库，再在处理任务中按 `template_uid` 复用：

```powershell
python -m document_engine.cli.main build-template `
  --template FormatProcess/tamplates/tamplate.docx `
  --repository template_repository
```

详见 `docs/template_style_anchor_delivery.md`。

## 批处理

```powershell
python -m document_engine.cli.main process `
  --input examples/input `
  --output output `
  --mode inplace `
  --batch `
  --recognition-mode rules
```

批处理会生成 `batch_summary.json`，单个文件失败不会阻断整体任务。

## 测试

```powershell
pytest
```

当前测试覆盖：

- RawDocument 序列化
- 标题识别
- 题注识别
- DocumentTree 构建与校验
- NumberingEngine
- TemplateProfile 加载
- RenderTree 生成
- QualityChecker
- DOCX 端到端集成
- 旧树/渲染/质量链路兼容测试

## 当前支持能力

- DOCX -> RawDocument -> Recognition -> DocumentTree -> RenderTree -> styled.docx 闭环。
- 默认 AI+规则识别，显式 `--recognition-mode rules` 可纯规则运行。
- 规则识别标题、图题、表题、公式编号候选和特殊区域。
- 标题层级跳变修复。
- caption 与最近图/表/公式目标绑定。
- 标题、图、表、公式编号。
- in-place 和 rebuild 两种 DOCX 渲染模式。
- 固定 DOCX 模板包样式复制和 JSON profile 输入。
- render_report 和 quality_report 记录失败、跳过、unsupported 和低置信度问题。

## 未完成能力

- PDF 高保真解析。
- DOCX 混排对象真实顺序的完整恢复。
- Word TOC / REF / SEQ / PAGEREF 字段插入。
- 页眉页脚、分节、奇偶页规则。
- 图片精确回写和复杂表格跨页控制。
- Word COM 高保真后端接入新包。
- 100/300/1000 页大文档性能基线。

详见 `docs/development_roadmap.md`。
