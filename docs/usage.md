# CLI 与工作流

安装项目后使用 `wordformatter`。源码运行的等价入口是 `python -m document_engine.cli.main`。

```powershell
python -m pip install -e .
wordformatter --help
```

## 命令总览

| 命令 | 作用 | 是否修改源文件 |
| --- | --- | --- |
| `process` | 创建运行工作区，完成识别、编译和质量门禁 | 否 |
| `prepare` | 创建可回放的外部决策工作区 | 否 |
| `compile` | 使用准备好的工作区和决策响应编译 | 否 |
| `build-template` | 扫描模板 DOCX 并缓存样式锚点 | 否 |
| `validate-template` | 校验 profile 与真实 DOCX 样式绑定 | 否 |
| `inspect-docx` | 只读检查 DOCX 包与原生对象 | 否 |

参数以 `wordformatter <command> --help` 为最终依据。

## process

最小规则模式：

```powershell
wordformatter process `
  --input input.docx `
  --template path\to\template-package `
  --template-type docx-bundle `
  --output output `
  --recognition-mode rules-only
```

`--template-type` 支持：

- `auto`：由路径和内容自动判断。
- `docx-template`：单个格式化 DOCX。
- `docx-bundle`：包含 `template.docx` 和 `template_profile.json` 的目录。
- `json-profile`：JSON profile；验证真实样式时还需要目标 DOCX。
- `template-uid`：由 `build-template` 注册到本地模板仓库的 UID。

`process --output` 是输出根目录，引擎会为每次运行创建单独工作区。主要结果包括 `run_result.json`、`styled.docx`、决策与渲染计划、质量报告、完整性报告和审计日志。

### Refinement 参数

```text
--refinement-enabled / --no-refinement-enabled
--refinement-profile <yaml-or-json>
--refinement-mode apply|dry-run|audit-only
--micro-typography / --no-micro-typography
--micro-typography-profile <yaml-or-json>
--cleanup-whitespace / --no-cleanup-whitespace
--cleanup-blank-paragraphs / --no-cleanup-blank-paragraphs
--safety-level conservative|standard|strict
--render-validation auto|word|libreoffice|none
--field-update-backend auto|word-com|libreoffice|update-on-open|none
--require-fresh-fields / --no-require-fresh-fields
--render-pdf / --no-render-pdf
```

`dry-run` 生成清单、计划和复核报告，不生成修改后的 DOCX；`audit-only` 只输出发现，不注册修改意图。正式执行前应先使用这两种模式核对配置和源锚点。

完整配置示例：

```powershell
wordformatter process `
  --input input.docx `
  --template path\to\template-package `
  --template-type docx-bundle `
  --output output `
  --recognition-mode rules-only `
  --refinement-profile examples\refinement\full-micro-architecture.yaml `
  --refinement-mode dry-run `
  --review-report output\refinement-review.html
```

模板样式始终优先。配置中的字体、字号、缩进、编号等详细样式只在模板缺少对应语义样式或编号定义时作为显式降级层使用。

## prepare 与 compile

外部系统决策时，先创建空工作区：

```powershell
wordformatter prepare `
  --input input.docx `
  --template path\to\template-package `
  --template-type docx-bundle `
  --output output\external-job `
  --recognition-mode external-file
```

外部系统读取 `decision_request.json`，生成与 request hash 绑定的 `decision_response.json`，然后执行：

```powershell
wordformatter compile `
  --workspace output\external-job `
  --decision-response output\external-job\decision_response.json
```

`compile` 会验证输入 SHA-256、配置、模板快照和决策 hash，因此同一工作区可审计回放，不能在两个阶段之间替换输入。

## 模板管理

建立样式锚点：

```powershell
wordformatter build-template `
  --template template.docx `
  --repository template_repository `
  --required-semantic-ids document_title,heading.1,heading.2,paragraph.body
```

验证模板包的核心样式：

```powershell
wordformatter validate-template `
  --template path\to\template-package `
  --template-type docx-bundle
```

同时证明扩展样式由模板或 refinement fallback 覆盖：

```powershell
wordformatter validate-template `
  --template path\to\template-package `
  --template-type docx-bundle `
  --refinement-profile examples\refinement\full-micro-architecture.yaml
```

核心样式是题目、1—4 级标题、正文、图题注和表题注，必须来自模板。Heading 5/6、图片容器、表格、公式、代码、脚注尾注、列表、附录、参考文献、启用范围内的目录样式，以及前置组件声明的 `required_style_roles` 属于逐角色验证的扩展样式。扩展角色可由模板锚点、模板 profile、模板样式目录或已启用且通过 schema 校验的 fallback 覆盖。显式指向不存在、歧义或类型错误样式的模板映射不能由 fallback 掩盖。

`validate-template` 的标准输出是 `template-validation-result-v2` JSON，包含 `status`、`template_core_valid`、`core_issues`、`optional_issues` 和逐角色 `refinement_coverage`。未提供 refinement 且模板缺少扩展角色时返回 `review_required`/`3`；完整覆盖返回 `passed`/`0`；核心缺失、配置存在但未启用、fallback 缺失/无效或显式模板映射错误返回 `blocked`/`4`。`valid` 只有在 `passed` 时为 `true`。

JSON profile 本身不包含真实 Word 样式事实，验证时需要额外传入 `--input-docx`。

## DOCX 只读检查

```powershell
wordformatter inspect-docx --input input.docx --output output\inventory.json
```

不提供 `--output` 时，清单只输出到标准输出。

## Provider

规则模式使用 `--recognition-mode rules-only`，不调用外部服务。AI Provider 可选：

- `openai`：使用 `OPENAI_API_KEY`。
- `dashscope`：使用 `DASHSCOPE_API_KEY`，模型和地址可由 `DASHSCOPE_MODEL`、`DASHSCOPE_BASE_URL` 覆盖。
- `deepseek`：使用 `DEEPSEEK_API_KEY`，默认 `deepseek-flash` 与 `https://api.deepseek.com`。
- `openai-compatible`：使用 `WORDFORMATTER_AI_API_KEY`、`WORDFORMATTER_AI_MODEL`、`WORDFORMATTER_AI_BASE_URL`。

`--provider-config` 只接受受支持的非敏感 JSON 字段。包含实际 API key、token、secret 或 password 的配置会被拒绝。Web 的 DeepSeek 路径使用 Responses API JSON Schema；Flash 风险样本自动升级 `deepseek-v4-pro`，仍不确定时进入人工预审。

## 本机 Web

```powershell
python -m pip install -e ".[web]"
wordformatter web --host 127.0.0.1 --port 8765 --open-browser
```

未配置认证模块时只能监听 loopback。任务依次经过上传安全检查、云调用确认、语义预审、执行、验证和最终 hash 确认。正式发布物是 DOCX 与审计 ZIP；PDF 路由保留但返回 `501 PDF_NOT_IMPLEMENTED`。

从安装、密钥配置、每个页面按钮、人工复核到正式下载的逐步说明见[本机 Web 手动操作手册](manual-web-workbench.zh-CN.md)。

## 退出码与自动化判断

| 状态 | 退出码 | 含义 |
| --- | ---: | --- |
| `passed` / `prepared` | 0 | 成功或准备完成 |
| `review_required` | 3 | 已生成结果，但需要人工复核 |
| `blocked` | 4 | 阻断性门禁失败 |
| `failed` | 1 | 普通执行失败 |

`process`、`prepare` 和 `compile` 的自动化系统应优先读取 `run_result.json` 中的 `status`、`output_docx` 和 `error`，并保存同一工作区内的审计及质量报告。`validate-template` 不创建运行工作区，自动化应解析其标准输出 JSON，并同时保留进程退出码。
