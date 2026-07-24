# WordFormatter 企业 DOCX 语义编译器

WordFormatter 将 DOCX 按“源事实 → 语义决策 → 文档树 → 精确样式绑定 → 原位编译 → 完整性门禁”处理。默认路径不会重写可见文本，不会重建图片、表格、域或未知对象；所有决策和格式操作均可追溯到原始 OOXML 对象。

当前企业交付主入口为 `src/document_engine`。`process_one()` 仅保留为 deprecated 兼容入口，新系统与 CLI 均使用 `document_engine.workflow`。

## 本机运行

本项目可以直接使用已有 Python 环境，不要求虚拟环境。本次交付实际验证环境为 `D:\Anaconda\python.exe`（Python 3.11.5）。

```powershell
cd D:\project\WF\wordFormatter
$env:PYTHONPATH='src'
D:\Anaconda\python.exe -m pytest -q
```

规则模式完整处理：

```powershell
$env:PYTHONPATH='src'
D:\Anaconda\python.exe -m document_engine.cli.main process `
  --input examples\enterprise\input.docx `
  --template examples\enterprise\template_package `
  --template-type docx-bundle `
  --output output `
  --recognition-mode rules-only `
  --provider rule-only `
  --strict
```

`review_required` 使用退出码 3，表示文件已安全生成但存在需要人工确认的语义；`blocked` 使用退出码 4；普通失败使用退出码 1。

## 外部决策回放

```powershell
D:\Anaconda\python.exe -m document_engine.cli.main prepare `
  --input examples\enterprise\input.docx `
  --template examples\enterprise\template_package `
  --template-type docx-bundle `
  --output output\external-job `
  --recognition-mode external-file `
  --provider external-file `
  --strict

# 外部系统读取 decision_request.json，按协议写出 decision_response.json。
D:\Anaconda\python.exe -m document_engine.cli.main compile `
  --workspace output\external-job `
  --decision-response output\external-job\decision_response.json
```

同一决策文件可以重复编译，不会再次调用 Provider。Provider 配置禁止包含 API Key；OpenAI 密钥只从 `OPENAI_API_KEY` 环境变量读取，模型通过 `OPENAI_MODEL` 或非敏感 provider 配置指定。

## 核心产物

每次正式运行生成 `source_inventory.json`、`raw_document.json`、`feature_report.json`、`rule_evidence.json`、`decision_request.json`、`decision_response.json`、`resolved_decisions.json`、`tree.json`、`style_catalog.json`、`style_bindings.json`、`render.json`、`render_report.json`、`content_integrity_report.json`、`quality_report.json/html`、`audit_log.json`、`styled.docx` 和 `run_result.json`。

样式在渲染前必须解析为唯一的 `style_id + style_name + style_type + template_hash`。模板缺失、冲突或依赖不完整时严格模式会阻断，不会静默回退到“看起来相近”的样式。

## 文档导航

- [架构](docs/architecture.md)
- [语义决策协议](docs/semantic_decision_protocol.md)
- [模板样式绑定](docs/template_style_binding.md)
- [DOCX 源引用](docs/docx_source_reference.md)
- [首个企业交付说明](docs/first_enterprise_delivery.md)
- [测试与验收](docs/testing_and_acceptance.md)
- [企业示例](examples/enterprise/README.md)

当前启用能力与限制以 `docs/first_enterprise_delivery.md` 为准；不宣称 PDF 高保真解析、目录/域重写、宏执行、浮动对象重排或 1000 页性能目标已经完成。
