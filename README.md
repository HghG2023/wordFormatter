# WordFormatter

WordFormatter 是面向 DOCX 的可审计语义排版引擎。正式流程按“源文档事实 → 语义决策 → 文档树 → 模板样式绑定 → refinement 计划 → 原位编译 → 完整性与质量门禁”执行，并保留可回放的 JSON 产物。

项目只接受 DOCX 作为正式工作流输入。宏观样式来自 DOCX 模板或模板包；表格、图片、目录、编号、题注、交叉引用、分节、页眉页脚等微观增强由显式 refinement 配置控制。未启用 refinement 时，不会自动执行这些增强。

## 安装

需要 Python 3.9 或更高版本。

```powershell
python -m pip install -e .
```

开发与测试：

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
```

本机 Web 与 DeepSeek：

```powershell
python -m pip install -e ".[web]"
$env:DEEPSEEK_API_KEY = "..."
wordformatter web --host 127.0.0.1 --port 8765 --open-browser
```

Web 未安装认证模块时拒绝非 loopback 监听。选择 `DeepSeek + Rules` 必须在任务页面明确确认云调用；敏感文档可使用 `Rules + 人工`，全程不调用模型。

如不安装包，也可以在仓库根目录设置 `$env:PYTHONPATH='src'` 后使用 `python -m document_engine.cli.main`。安装后推荐直接使用 `wordformatter`。

## 快速开始

使用仓库内的无业务数据示例，以规则模式执行完整流程：

```powershell
wordformatter process `
  --input examples\enterprise\input.docx `
  --template examples\enterprise\template_package `
  --template-type docx-bundle `
  --output output `
  --recognition-mode rules-only
```

`process` 会在输出根目录内创建独立运行工作区。源文件不会被覆盖；只有编译和阻断性门禁通过后才发布工作区中的 `styled.docx`。

## Refinement

建议先生成不修改 DOCX 的计划：

```powershell
wordformatter process `
  --input examples\enterprise\input.docx `
  --template examples\enterprise\template_package `
  --template-type docx-bundle `
  --output output `
  --recognition-mode rules-only `
  --refinement-profile examples\refinement\full-micro-architecture.yaml `
  --refinement-mode dry-run
```

检查 `document_refinement_plan.json`、`refinement_validation_report.json`、`review_items.json` 和 `review_report.html` 后，再把模式改为 `apply`。默认和完整配置说明见 [Refinement 配置](docs/configuration/refinement.md)，较小的表格配置见 [Refinement 示例](examples/refinement/README.md)。

## 可回放的外部决策

`prepare` 创建固定工作区，`compile` 使用符合协议的外部决策响应完成编译：

```powershell
wordformatter prepare `
  --input examples\enterprise\input.docx `
  --template examples\enterprise\template_package `
  --template-type docx-bundle `
  --output output\external-job `
  --recognition-mode external-file

wordformatter compile `
  --workspace output\external-job `
  --decision-response output\external-job\decision_response.json
```

响应格式和 request hash 约束见 [语义决策协议](docs/semantic_decision_protocol.md)。

## CLI 命令

- `process`：prepare、语义决策、compile 和质量门禁的一体化入口。
- `prepare`：生成外部决策工作区，不编译 DOCX。
- `compile`：使用已有工作区和决策响应进行确定性编译。
- `build-template`：扫描 DOCX 模板并建立可复用样式锚点。
- `validate-template`：校验模板核心样式，并逐角色核对扩展样式是否由模板或已启用的 refinement fallback 覆盖。
- `inspect-docx`：只读检查 DOCX 包和原生对象清单。
- `capability list|describe`：列出可独立启用的排版能力及配置 Schema。
- `web`：启动本机 FastAPI/Jinja2/HTMX 工作台。

完整参数以 `wordformatter <command> --help` 和 [CLI 使用说明](docs/usage.md) 为准。

模板发布前可同时验证模板与完整 refinement 降级层：

```powershell
wordformatter validate-template `
  --template templates\enterprise-tamplate\enterprise_tamplate.docx `
  --template-type docx-template `
  --refinement-profile examples\refinement\full-micro-architecture.yaml
```

模板必须自身提供 `document_title`、1—4 级标题、正文、图题注和表题注。其他扩展角色按精确角色核对：模板样式目录已有，或相应功能与 `style_fallbacks` 已启用且 fallback 定义完整，均视为有覆盖。核心角色缺失、显式模板映射错误、fallback 禁用或定义无效仍会阻断；实际编译阶段的严格样式绑定不会因该预检分级而放宽。

## Provider 与凭据

规则模式不需要网络或密钥。AI 模式支持一等 `deepseek`，并兼容 `openai`、`dashscope` 和 `openai-compatible`；配置文件只允许非敏感参数，密钥必须通过对应环境变量传入。DeepSeek 只读取 `DEEPSEEK_API_KEY`，默认端点为 `https://api.deepseek.com`。

Web 正式路径固定使用 Responses API JSON Schema：`deepseek-flash` 处理常规分类，低置信、规则冲突和关系歧义升级 `deepseek-v4-pro`，仍不确定则进入人工预审。模型只输出语义决策，不生成 OOXML、不改写正文、不决定发布。日志不记录 API Key、Authorization、完整 prompt 或原始响应正文。

## 状态与退出码

- `passed`、`prepared`：退出码 `0`。
- `review_required`：退出码 `3`，产物已生成但存在人工复核项。
- `blocked`：退出码 `4`，阻断性校验未通过。
- `failed`：退出码 `1`。

对 `validate-template`，`0` 表示核心和扩展角色均已证明覆盖，`3` 表示核心完整但未提供 refinement、扩展覆盖仍需复核，`4` 表示核心缺失或所提供的映射/fallback 无效；其 `valid` 只有在退出 `0` 时为 `true`。本机 Web 同时报告 `pipeline_status` 与 `release_status`。即使工作区 DOCX 已生成，也必须验证通过、处理必要复核并由最终复核人确认当前 DOCX hash，才会生成 `<原文件名>.formatted.docx` 与 `<原文件名>.audit.zip`。PDF 当前明确返回 `501 PDF_NOT_IMPLEMENTED`，不生成空文件，也不阻止 DOCX 发布。

## 文档

- [本机 Web 手动操作手册](docs/manual-web-workbench.zh-CN.md)
- [代码导航与完整函数/类索引](docs/code-reference/README.md)
- [系统架构](docs/architecture.md)
- [CLI 与工作流](docs/usage.md)
- [模板 Profile](docs/template_profile_spec.md)
- [模板样式绑定](docs/template_style_binding.md)
- [Refinement 配置](docs/configuration/refinement.md)
- [微排版配置](docs/configuration/micro_typography_profiles.md)
- [测试与验收](docs/testing_and_acceptance.md)
- [文本安全规则](docs/safety/text_fidelity_and_cleanup.md)
- [全面审计基线](docs/audit/2026-08-28-comprehensive-audit.md)
- [目标架构 v1](docs/architecture/target-architecture-v1.md)
- [迁移路线 v1](docs/architecture/migration-roadmap-v1.md)

审计报告保留历史基线，实施状态以当前代码、CLI `--help`、配置校验器和自动测试为准。
