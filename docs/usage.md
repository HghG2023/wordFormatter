# Usage

## 使用本机 Python

项目不要求虚拟环境。当前验证命令使用本机 `D:\Anaconda\python.exe`：

```powershell
cd D:\project\WF\wordFormatter
$env:PYTHONPATH='src'
D:\Anaconda\python.exe -m pytest -q
```

## 零配置规则模式

未选择 Provider 时默认运行 `rules-only`：

```powershell
D:\Anaconda\python.exe -m document_engine.cli.main process `
  --input examples\enterprise\input.docx `
  --template examples\enterprise\template_package `
  --template-type docx-bundle `
  --output output
```

## 统一表格细节增强

公司模板和默认统一表格配置的正式命令示例：

```powershell
D:\Anaconda\python.exe -m document_engine.cli.main process `
  --input C:\path\to\input.docx `
  --template templates\enterprise-tamplate\enterprise_tamplate.docx `
  --template-type docx-template `
  --output output `
  --recognition-mode rules-only `
  --provider rule-only `
  --strict `
  --refinement-enabled `
  --refinement-mode apply `
  --micro-typography `
  --micro-typography-profile examples\refinement\table-unified.yaml `
  --safety-level conservative
```

默认 refinement 只启用表格和图片处理。表格配置遵循模板优先：保留模板/源样式、字体、字号和列宽，只在顶部连续 1–2 行识别表头并由表格处理器集中加粗一次，自动重复已验证表头，按 `auto` 决定行跨页，使用内容感知水平对齐和垂直居中，不执行文本清理。超过 48 字的表头单元格默认不加粗，以限制重排。图片保持纵横比，最大宽度 6.0 英寸，浮动状态保留，低于 150 DPI 只提示复核。其他增强必须显式启用，不设置默认配置。

无法识别尺寸的 EMF/WMF 等媒体会保留原文件和关系，只把度量标记为未知。真实 PDR 已完成正式流程并发布 `styled.docx`；不要通过手工修改输入、模板或程序输出绕过审计和门禁。

## 阿里云百炼

密钥只放在当前进程环境中。设置 `dashscope` 后，CLI 自动推导 `hybrid-permissive`：

```powershell
$env:DASHSCOPE_API_KEY='<在本机设置>'
$env:WORDFORMATTER_AI_PROVIDER='dashscope'

D:\Anaconda\python.exe -m document_engine.cli.main process `
  --input examples\enterprise\input.docx `
  --template examples\enterprise\template_package `
  --template-type docx-bundle `
  --output output
```

也可以不设置 `WORDFORMATTER_AI_PROVIDER`，在命令中增加 `--provider dashscope`。默认模型为 `qwen-plus`；需要覆盖时设置：

```powershell
$env:DASHSCOPE_MODEL='<已开通的模型>'
$env:DASHSCOPE_BASE_URL='https://Workspace兼容接口/compatible-mode/v1'
```

首次接入建议保留默认 `hybrid-permissive`。首次识别完成后，系统会统一比较全文标题，只把异常标题回送 AI，并限制为保持、降到更深层级或降为正文；AI 不能升级标题。若无可用 AI Provider，异常标题会保留当前角色并进入 `heading_hierarchy_report.json` 和人工复核。如需 AI 失败即阻断，显式增加 `--recognition-mode hybrid-strict --strict`。

## 其他 OpenAI 兼容服务

```powershell
$env:WORDFORMATTER_AI_PROVIDER='openai-compatible'
$env:WORDFORMATTER_AI_API_KEY='<在本机设置>'
$env:WORDFORMATTER_AI_MODEL='<模型名>'
$env:WORDFORMATTER_AI_BASE_URL='https://服务地址/v1'
```

`openai-compatible` 默认调用 Chat Completions JSON Object。非敏感高级参数仍可通过 `--provider-config config.json` 覆盖：`model`、`base_url`、`api_key_env`、`api_style`、`structured_output`、`timeout`、`max_retries`、`batch_size`、`max_response_bytes`。配置文件中的实际 API Key、token、secret 或 password 会被拒绝。

## 外部决策回放

```powershell
D:\Anaconda\python.exe -m document_engine.cli.main prepare `
  --input examples\enterprise\input.docx `
  --template examples\enterprise\template_package `
  --template-type docx-bundle `
  --output output\external-job `
  --recognition-mode external-file

D:\Anaconda\python.exe -m document_engine.cli.main compile `
  --workspace output\external-job `
  --decision-response output\external-job\decision_response.json
```

## Agent Skill 预留接口

`AgentSkillDecisionProvider` 使用 `wordformatter-agent-skill-v1` 调用信封封装 `StructureDecisionRequest`，并强制校验返回的 `StructureDecisionResponse`。该入口当前未注册到 CLI，且库调用构造时 `enabled=False`，因此不会被当前任务误用。未来接入具体 Agent 平台时只实现信封传输，不修改 RawDocument、Resolver、DocumentTree 或渲染主链路。
