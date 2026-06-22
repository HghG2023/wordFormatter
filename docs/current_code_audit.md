# Current Code Audit

## 当前项目目录结构

当前仓库同时存在旧实验链路和新的包化主链路：

- `main.py`: 旧 CLI 入口，串联 COM 提取、旧结构识别、旧渲染和质量报告。
- `FileProcess/`: 旧 DOCX/PDF 输入处理，主要依赖 Word COM。
- `StructuralAnalysis/`: 旧规则识别、AI 识别、DocumentTree 构建和校验。
- `RenderProcess/`: 旧 RenderTree、编号、题注、布局操作和 WordRenderer。
- `QualityProcess/`: 旧质量报告。
- `FormatProcess/`: 旧模板样式复制和后处理。
- `src/document_engine/`: 新增工程化主包，按目标文档拆分输入、RawDocument、识别、DocumentTree、模板、编号、题注、引用、布局、RenderTree、renderer、质量、批处理和 CLI。
- `tests/`: 旧 unittest 兼容测试和新增 pytest 单元/集成测试。
- `examples/`: 新增默认模板、示例输入和 CLI 输出目录。
- `docs/`: 新增审计、计划和使用文档。

## 已完成能力

- 旧链路已有 COM 优先的 DOCX 提取、规则/AI 识别、树构建、RenderTree 和质量报告骨架。
- 新链路已提供 `python-docx` fallback，可在无 Word COM 环境下打通 DOCX -> JSON 中间产物 -> styled.docx。
- TXT、Markdown、OCR JSON 输入适配器已可生成 RawDocument；PDF 适配器已有明确接口和审计占位。
- RawDocument、DocumentTree、RenderTree 均可保存为 JSON 并重新加载。
- 规则识别已支持标题、图题、表题、公式编号候选和特殊区域。
- DocumentTree builder 已支持标题层级修复、章节挂载、caption 与图/表/公式目标绑定。
- Template Profile Center 已支持单文件或目录模板包加载。
- NumberingEngine、CaptionEngine、ReferenceEngine、LayoutEngine 已拆分为独立模块。
- InPlace Renderer 和 Rebuild Renderer 均已提供；高级表格/域操作不假装完成，会进入 render_report 和 quality_report。
- CLI 已支持单文件和批处理形态。

## 可复用代码

- `StructuralAnalysis/RulesRecog/TitleRecog.py` 的旧规则思想可继续并入新 `recognition.rules`。
- `StructuralAnalysis/build_tree.py` 的标题栈、caption 绑定和孤儿资产审计逻辑可继续参考。
- `RenderProcess/numbering_engine.py`、`caption_engine.py`、`layout_engine.py` 已被新模块吸收为更清晰的包边界。
- `QualityProcess/checker.py` 的质量报告结构已在新 `quality` 包中延续。
- `FormatProcess` 的 Word COM/样式复制能力可作为未来高保真后端保留。

## 主要问题

- 旧主路径强依赖 Word COM，不适合无 Word 环境和 CI。
- 旧数据模型字段与目标文档不完全一致，`DocumentTree` 和 `RenderTree` 字段命名也不统一。
- 旧 CLI 输出文件名与目标验收要求不完全一致，例如 `extract.json` 与 `raw_document.json`。
- 旧模块边界有历史命名问题，例如 `tamplates`、`sechema.json`。
- PDF/OCR、页眉页脚、TOC、Word 字段、重复表头、图片精确回写等商业级能力仍未高保真实现。

## 与 project_target.md 的差距

- 已打通主链路，但不是商业最终版。当前为工程化 V2 骨架加可运行 fallback。
- DOCX 表格、图片、公式可被发现或占位处理，但高保真位置映射和复杂 OOXML 操作仍需增强。
- PDF 仅有接口占位；OCR JSON 为轻量文本块输入。
- 目录、图目录、表目录、页眉页脚、Word REF/SEQ/PAGEREF 字段仍是接口或报告占位。
- 大文档性能、Word COM 进程清理、1000 页基线尚未完成。

## 下一步实现顺序

1. 将旧 COM 后端接入 `document_engine.renderer`，作为可选高保真 backend。
2. 用 OOXML 实现重复表头、图片尺寸回写、TOC/REF/SEQ 字段插入。
3. 增强 DOCX adapter，保持段落、表格、图片在文档流中的真实顺序。
4. 补充样式存在性检查和模板 DOCX 读取。
5. 扩展 PDF/OCR 输入，加入坐标和版面结构。
6. 建立更大的 fixtures 和批处理稳定性测试。

