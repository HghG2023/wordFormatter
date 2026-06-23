# 项目代码层面说明报告

## 1. 主线边界

`EnterpriseProductVersion` 分支只保留企业产品主线工程：

```text
src/document_engine
```

CLI 唯一入口：

```powershell
python -m document_engine.cli.main
```

根目录旧入口和历史兼容目录已从该分支移除。后续产品功能、修复和扩展应进入 `src/document_engine` 对应模块。

## 2. 主线流水线

当前代码主流程为：

```text
input/raw -> recognition -> tree -> render_tree -> renderer -> quality
                     template -> render_tree
```

核心产物包括：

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

## 3. 模块说明

- `raw`：统一 RawDocument / RawItem 模型和序列化。
- `input`：DOCX、TXT、Markdown、OCR JSON、PDF 输入适配。
- `recognition`：规则识别与 AI 扩展边界。
- `tree`：DocumentTree 构建、校验和序列化。
- `template`：JSON profile、标准 DOCX bundle 和模板仓库 UID 加载。
- `template_style`：模板扫描、样式锚点识别、校验和仓库存储。
- `numbering`：标题、图、表、公式编号。
- `caption`：题注和目标对象绑定。
- `reference`：引用候选检测。
- `layout`：布局操作生成。
- `render_tree`：RenderTree 构建、校验和序列化。
- `renderer`：in-place / rebuild DOCX 渲染和样式复制。
- `quality`：质量报告和问题归并。
- `batch`：批处理入口和汇总。
- `cli`：命令行入口。

## 4. 模板策略

默认模板为：

```text
examples/templates/default/template_profile.json
```

标准 DOCX 模板包必须包含：

```text
template.docx
template_profile.json
```

历史样式映射文件不再作为兼容输入。需要复用真实 Word 样式时，应通过 `build-template` 建立模板锚点仓库，再用 `template_uid` 处理文档。

## 5. 识别策略

默认识别模式为 `rules`。`ai_rules` 保留为主线 AI provider 的显式扩展位，但不会导入历史 AI 模块。

## 6. 渲染策略

渲染器只消费 RenderTree，不重新识别文档结构。样式复制由 `renderer.style_copy` 中的主线 `python-docx` 样式 XML 后端执行。未来如需 Word COM 或 OOXML 高保真后端，应在 `src/document_engine/renderer` 下实现。

## 7. 验证状态

当前测试覆盖：

- RawDocument 序列化。
- 中文标题和题注规则识别。
- DocumentTree 构建和标题层级修复。
- NumberingEngine。
- TemplateProfile 加载和校验。
- RenderTree 构建。
- QualityChecker。
- DOCX 端到端处理。
- 主线 tree/render/quality 闭环。
