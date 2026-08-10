# Refinement 配置示例

本目录只保存可复用配置，不保存某次运行生成的计划、报告或 DOCX。

## 配置文件

- `company-report.yaml`：启用大部分 refinement 功能的公司报告示例，适合先执行 `dry-run`。
- `full-micro-architecture.yaml`：完整的模板优先配置参考，覆盖目录 1–9 级、编号、题注、交叉引用、表格/图片预设、分节、页面、页眉页脚、列表/附录和技术内容。
- `table-unified.yaml`：只关注统一表格微排版的保守配置。

文档相关的组件路径和插入锚点不能跨文档通用，应在审查目标文档的 dry-run 清单后补充。

## 先生成计划

```powershell
wordformatter process `
  --input examples\enterprise\input.docx `
  --template examples\enterprise\template_package `
  --template-type docx-bundle `
  --output output `
  --recognition-mode rules-only `
  --refinement-profile examples\refinement\full-micro-architecture.yaml `
  --refinement-mode dry-run `
  --review-report output\refinement-review.html
```

核对运行工作区中的 `document_refinement_plan.json`、`refinement_validation_report.json`、`review_items.json` 和 HTML 复核报告。确认后把 `--refinement-mode` 改为 `apply`。

## 表格保守配置

```powershell
wordformatter process `
  --input input.docx `
  --template template.docx `
  --template-type docx-template `
  --output output `
  --recognition-mode rules-only `
  --strict `
  --refinement-enabled `
  --refinement-mode apply `
  --micro-typography-profile examples\refinement\table-unified.yaml `
  --safety-level conservative
```

该配置保留模板/源表格样式、字体、字号和列宽；只识别顶部连续表头，限制表头行数，并以单次幂等操作处理表头加粗、重复表头、跨页、对齐、段落和单元格边距。表格文本清理默认关闭。

完整字段和优先级见 [Refinement 配置](../../docs/configuration/refinement.md) 与 [微排版配置](../../docs/configuration/micro_typography_profiles.md)。
