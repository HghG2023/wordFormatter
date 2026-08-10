# Template Style Anchor Delivery

## 目标

模板样式锚点机制用于把稳定的 `semantic_id` 映射到真实 `.docx` 模板中的样式来源，再沿用现有格式复制链路生成 Word。系统不从 JSON 生成字体、字号、行距等样式细节。

## 模块职责

- `template_style.repository`：模板 SHA-256、模板 UID、仓库索引和包目录读写。
- `template_style.scanner`：轻量扫描 `.docx`，输出段落、drawing/image、表格自身样式、样式目录和编号摘要。
- `template_style.anchor_detector`：从扫描摘要识别锚点候选，支持 marker、锚点表、hint 和规则识别。
- `template_style.anchor_mapping`：定义 `StyleAnchor` 和 `StyleAnchorMapping`，负责 JSON 序列化。
- `template_style.validator`：只校验 mapping，不修改 mapping。
- `template_style.builder`：编排扫描、识别、校验、入库。
- `renderer.style_copy`：只负责把模板样式复制到目标文档，使用主线 `python-docx` 样式 XML 后端。
- `renderer.operation_executor`：只执行 RenderOperation，不扫描模板、不判断语义。

## CLI

构建模板锚点：

```powershell
python -m document_engine.cli.main build-template `
  --template path\to\template.docx `
  --repository template_repository `
  --required-semantic-ids document_title,heading.1,heading.2,heading.3,heading.4,heading.5,heading.6,paragraph.body,figure.container,caption.figure,caption.table,table.default
```

使用模板仓库 UID 处理文档：

```powershell
python -m document_engine.cli.main process `
  --input path\to\input.docx `
  --template tpl_xxxxxxxx_contract_xxxxxxxx `
  --template-type template-uid `
  --template-repository template_repository `
  --output output `
  --recognition-mode rules-only
```

## Python API

```python
from document_engine.template_style import build_template_anchors

result = build_template_anchors(
    "template.docx",
    repository_root="template_repository",
    required_semantic_ids=["heading.1", "paragraph.body"],
)
```

## 仓库结构

```text
template_repository/
  index.json
  packages/
    tpl_<hash>_contract_<hash>/
      source.docx
      style_anchor_mapping.json
      validation_report.json
      scan_summary.json
```

`prepare` 会把映射作为 `template-snapshot-v2` 的 `style_anchor_mapping.json` 一并复制到任务工作区，确保后续 `compile` 和离线回放不依赖外部模板仓库。模板 UID profile 使用运行时角色和唯一 `style_id`，不会生成逗号拼接候选。

## 错误边界

- 缺少必需锚点时，模板构建失败。
- 样式复制失败时，`render_report.json` 记录 backend、失败样式、候选名和 fallback 错误。
- 渲染阶段只读取 mapping，不重新识别模板。
- v1 快照仍可读取；若旧快照 profile 不足以覆盖实际角色，则以 `TEMPLATE_STYLE_MISSING` 阻断，并要求通过 `build-template --force` 重建。
- JSON profile 是默认逻辑模板；需要 Word 样式事实时必须构建标准 DOCX 模板包或模板仓库 UID。
