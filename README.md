# WordFormatter 企业 DOCX 语义编译器

> 当前状态（2026-07-29）：代码基线 `dfdc297` 加当前工作区修复，自动测试 `168 passed, 1 skipped in 22.21s`。真实 PDR + 公司模板的正式运行已发布 `styled.docx`，状态为 `review_required`；4227 个渲染操作全部成功，内容、结构、媒体、关系和模板校验通过。新增的全局标题层级校验在规则模式下报告 130 个待复核标题，107 张表均只执行一次经顶部位置验证的表头加粗。详见 [当前 PDR 功能审计](docs/testing/pdr_current_function_audit_20260729.md)。

## 企业级细节排版增强

可选的 refinement 子系统现已提供原生域/书签/编号/节/表格/图片清单、可审阅的确定性计划、事务式 OOXML 执行、Word COM/LibreOffice/打开时更新终结器，以及计划感知的完整性门禁。旧调用方未显式启用时保持原行为。

从 `--refinement-profile examples/refinement/company-report.yaml --refinement-mode dry-run` 开始；完整配置、架构和运维说明见 `docs/configuration/refinement.md`、`docs/architecture/refinement-subsystem.md` 与 `docs/operations/word-com-finalizer.md`。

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

同一决策文件可以重复编译，不会再次调用 Provider。Provider 配置禁止包含 API Key；密钥只从环境变量读取。

## 通用 AI Provider

当前主链路支持 `openai`、`dashscope` 和 `openai-compatible`。选择 AI Provider 且未显式指定识别模式时，CLI 自动使用带规则回退和审计记录的 `hybrid-permissive`，因此不再需要 provider JSON 文件。

阿里云百炼最简配置只需要在当前 PowerShell 会话设置密钥和服务商：

```powershell
$env:DASHSCOPE_API_KEY='<在本机设置，不要写入文件>'
$env:WORDFORMATTER_AI_PROVIDER='dashscope'
$env:PYTHONPATH='src'
D:\Anaconda\python.exe -m document_engine.cli.main process `
  --input examples\enterprise\input.docx `
  --template examples\enterprise\template_package `
  --template-type docx-bundle `
  --output output
```

`dashscope` 默认使用 `qwen-plus`、公共 OpenAI 兼容地址和 `chat.completions + json_object`，可在本机通过 `DASHSCOPE_MODEL`、`DASHSCOPE_BASE_URL` 覆盖。企业 Workspace 地址应写入 `DASHSCOPE_BASE_URL`，不写入仓库。

其他 OpenAI 兼容服务统一使用：

```powershell
$env:WORDFORMATTER_AI_PROVIDER='openai-compatible'
$env:WORDFORMATTER_AI_API_KEY='<在本机设置>'
$env:WORDFORMATTER_AI_MODEL='<模型名>'
$env:WORDFORMATTER_AI_BASE_URL='https://服务地址/v1'
```

远程地址必须使用 HTTPS；仅 `localhost`、`127.0.0.1` 和 `::1` 允许 HTTP。本机已有 `openai 1.3.6` 可运行兼容 Chat Completions 路径；OpenAI 原生 Responses 路径需要带 Responses API 的较新 SDK。

未来 Agent Skill 使用 `AgentSkillDecisionProvider` 的 `wordformatter-agent-skill-v1` 信封接入相同的中立决策协议。该适配器当前不进入 CLI，构造后也默认禁用，不会影响现有流程。

## 核心产物

成功运行会生成 `source_inventory.json`、`raw_document.json`、`feature_report.json`、`rule_evidence.json`、`decision_request.json`、`decision_response.json`、`heading_hierarchy_report.json`、`resolved_decisions.json`、`tree.json`、`style_catalog.json`、`style_bindings.json`、`render.json`、`render_report.json`、`content_integrity_report.json`、`quality_report.json/html`、`audit_log.json`、`styled.docx` 和 `run_result.json`。准备阶段失败也会生成终态 `audit_log.json` 与 `run_result.json`，但不会伪造后续产物或发布 `styled.docx`。

样式在渲染前必须解析为唯一的 `style_id + style_name + style_type + template_hash`。模板缺失、冲突或依赖不完整时严格模式会阻断，不会静默回退到“看起来相近”的样式。

## 文档导航

- [架构](docs/architecture.md)
- [语义决策协议](docs/semantic_decision_protocol.md)
- [模板样式绑定](docs/template_style_binding.md)
- [DOCX 源引用](docs/docx_source_reference.md)
- [首个企业交付说明](docs/first_enterprise_delivery.md)
- [测试与验收](docs/testing_and_acceptance.md)
- [当前 PDR 功能审计](docs/testing/pdr_current_function_audit_20260729.md)
- [端到端流程状态](docs/project_flow/current_flow.md)
- [文档状态索引](docs/documentation_status.md)
- [企业示例](examples/enterprise/README.md)

当前启用能力与限制以 `docs/first_enterprise_delivery.md` 和本次 PDR 审计为准；该 PDR 已安全发布，但不把 10 页视觉抽查扩展为全页或跨平台保证，也不宣称 PDF 高保真解析、宏执行或浮动对象重排已经完成。
