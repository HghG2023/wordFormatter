# Codex 第二次严格排版测试、受控局部介入与全效果视觉审计 Prompt

> 将本文件完整交给一个新的 Codex 任务执行。执行者必须完成“测试 → 冻结备份 → 独立审计”。默认不得修改项目实现或美化测试结果；仅在本文件“局部介入政策”全部条件满足时，允许修改本次输出目录内的隔离运行时副本，绝不修改仓库工作树。本文件本身只是一份执行指令，不代表测试或审计已经执行。

> 本 Prompt 只能在用户已经依据 `full-test/CODEX_SECOND_STRICT_FORMATTING_PRETEST_AND_REPAIR_PLAN.md` 作出源码修复决定后启动。Test 执行者不得读取该计划中的缺陷结论作为黑盒测试依据；只从当前公开 README、CLI/配置和本次预检日志证明 AI thinking 可显式关闭、关键日志可用且满足正式运行门禁。不能证明时只生成预检阻断证据，不启动正式 AI Dry-run。

## 1. 目标与阶段边界

使用当前仓库和固定输入，独立执行第二次完整的严格高质量 AI + rules 排版，然后冻结并备份全部测试结果。随后对该次真实输出执行完全独立的当前状态审计：既核对程序报告与 OOXML 事实，也逐页检查真实 Word 人眼视觉效果，证明每个计划中的排版操作是否实际落地。

本任务分为两个权限不同的阶段：

1. **Test 阶段（基线黑盒，受控介入例外）**：基线尝试只能使用程序公开能力完成排版。只读参考根目录 `README.md`、README 明确引用的公开配置/说明、CLI `--help` 和本次程序生成的报告；禁止读取 `src/`、`tests/`、Git 历史和旧审计结论，禁止使用外部脚本直接加工 DOCX。只有基线失败且通过“局部介入资格证明”后，才可最小范围读取相关 Provider 接入文件，并在输出目录的隔离副本中修改。
2. **Audit 阶段（白盒与视觉全开放）**：必须以已冻结的测试备份为审计对象。允许 Codex 只读检查源码、测试、OOXML、报告 schema、Word/LibreOffice 渲染结果，允许使用 Python、PowerShell、Word COM、LibreOffice、PDF/图片工具和视觉检查；禁止修改源代码、配置示例、三个输入、模板、冻结的 DOCX 或测试证据，禁止重新排版来消除发现项。

这不是修复任务，也不是发展规划。失败、阻断、缺失和视觉偏差都应作为当前事实保留。

## 2. 固定输入

从仓库根目录解析以下路径：

| 用途 | 固定路径 |
| --- | --- |
| 主输入 | `full-test/input-file/排版测试文件-只正文.docx` |
| 封面组件 | `full-test/input-file/排版测试文件-只封面.docx` |
| 修订页组件 | `full-test/input-file/排版测试文件-只额外修订页.docx` |
| 公司模板 | `templates/enterprise-tamplate/enterprise_tamplate.docx` |
| 公开完整 refinement | `examples/refinement/full-micro-architecture.yaml` |
| 当前状态审计基线 | `full-test/CURRENT_STATE_FULL_AUDIT_PLAN.md` |

如果公司模板缺失，可从 `useless/templates/enterprise-tamplate/enterprise_tamplate.docx` **复制**恢复；不得移动、删除或改写归档副本。恢复后执行 `git check-ignore`，目标模板未被忽略则停止 Test，不修改 `.gitignore`。

三个输入、模板和公共配置始终只读。开始、Test 结束、备份后和 Audit 结束均核对 SHA-256；任何变化都记为证据污染并阻断发布结论。

## 3. 独立输出结构

创建新的运行 ID：`second-full-formatting-<yyyyMMdd-HHmmss>`。不得使用或覆盖第一次测试/审计目录。

```text
full-test/output/<run-id>/
├── working/
│   ├── 00-preflight/
│   ├── 01-anchor-discovery/
│   ├── 02-strict-dry-run/
│   │   ├── baseline/
│   │   └── assisted-INT-<nnn>/
│   ├── 03-strict-apply/
│   │   ├── baseline/
│   │   └── assisted-INT-<nnn>/
│   ├── config/
│   ├── review/
│   ├── interventions/
│   │   ├── intervention-ledger.jsonl
│   │   └── INT-<nnn>/
│   ├── final/
│   │   ├── baseline/
│   │   └── assisted/INT-<nnn>/
│   └── execution-summary.md
└── backup/
    ├── snapshot/
    ├── SHA256SUMS.txt
    └── backup-verification.md

full-test/audit-results/<run-id>-visual-audit/
├── 00-baseline/
├── 01-contract-and-plan/
├── 02-ooxml-diff/
├── 03-word-render/
│   ├── pdf/
│   ├── pages/
│   └── evidence-crops/
├── 04-cross-renderer/
├── 05-effect-verification/
├── 06-findings/
├── 07-intervention-audit/
├── FINAL_SECOND_FORMATTING_VISUAL_AUDIT.md
├── AUDIT_COMPLETION_CHECKLIST.md
└── SHA256SUMS.txt
```

Test 备份只能从 `working/` 复制到 `backup/snapshot/`，不得备份父目录造成递归。Audit 只读使用 `backup/snapshot/`，不得以仍可能变化的 `working/` 作为唯一事实来源。

## 4. 全局安全与证据规则

1. 每个关键命令保存：脱敏命令、开始/结束时间、退出码、stdout、stderr、超时状态和产物清单。
2. 从根目录 `.env` 静默加载 AI 参数，只验证以下变量去除首尾空白后非空，禁止输出值或完整环境变量：
   - `WORDFORMATTER_AI_PROVIDER`
   - `WORDFORMATTER_AI_API_KEY`
   - `WORDFORMATTER_AI_MODEL`
   - `WORDFORMATTER_AI_BASE_URL`
3. 正式 AI Provider 固定使用公开接口中的 `openai-compatible`。API Key 不得写入命令、派生配置、报告或截图；意外泄漏立即对可读日志原位脱敏并登记。
4. 不修改源 DOCX、模板、最终 DOCX。允许复制、读取、解包到审计目录、渲染只读副本和导出 PDF；禁止打开后保存回原文件。
5. Test 失败后不得改成 rules-only、permissive、非 strict、非 `replace-template-owned`、非 safe 或关闭质量门禁重试。`replace-template-owned` 只允许公司模板接管其明确拥有的样式，不放宽实际角色的精确绑定或未计划变化门禁。
6. 正式 `hybrid-strict` Dry-run 和 Apply 各执行一次主尝试；仅当主尝试满足局部介入资格时，各允许一次独立恢复尝试。原失败必须冻结，禁止覆盖或反复碰运气。
7. Audit 不得重跑正式排版，不得修改结果来验证“修复后会怎样”。有界的只读解析、独立导出和渲染不算重跑排版。
8. Strict Dry-run 和 Strict Apply 的外层进程总超时分别固定为 `500s`；退出 `124` 视为该阶段超时边界结果。不得在超时后自动增加时间、降低严格度或重跑。
9. AI thinking 必须通过当前公开配置显式设为 `disabled`，并由脱敏请求元数据证明实际生效。禁止依赖 Provider 默认值，禁止输出请求正文、响应正文或秘密来证明该设置。

### 4.1 局部介入政策

局部介入不是修复产品，也不是把失败结果加工成成功结果。它只用于证明“外部 API 已正常工作，而当前测试接入存在机械性兼容差异”时，帮助第二次测试继续收集完整证据。任何介入后的运行必须标记为 `assisted`，不能改写原程序基线结论。

#### 允许的最小介入

每个介入 ID 最多修改隔离副本中的 `2` 个文件、合计 `20` 行有效代码；不得安装、删除或升级依赖。只允许：

- 在当前进程内映射环境变量别名，不输出、哈希或记录秘密值；
- 在程序已公开支持的 `responses` 与 `chat-completions` API 风格之间选择；
- 对同一 API 响应内容使用一对一等价字段别名，例如 `output_text` 与 `message.content`，不得改变原始文本；
- 在保持 HTTPS scheme、host 和 port 完全相同的前提下，规范化尾斜杠或 `/v1`；
- 调整 Windows 路径、引号、UTF-8/BOM 等纯测试接入问题；
- 不允许通过局部介入改变正式 `500s` 阶段总超时；只有程序公开配置已支持的单请求/Word COM 子阶段超时字段名可做一对一名称兼容，数值不得超过正式派生配置；
- 按 CLI `--help` 或当前公开 schema 已证明等价的名称，调整本次派生配置的非敏感字段。

#### 绝对禁止

- 修改仓库工作树中的源码、测试、模板、输入、公共配置或 Git 状态；
- 修复识别、决策、层级、模板/样式绑定、宏观排版、refinement、编译、字段、PDF、质量门禁、状态聚合或发布逻辑的任何 Bug；
- 补充当前不存在的功能、插件、处理器、字段后端或渲染能力；
- 修改 AI system/user prompt、模型、温度、语义角色、置信度、source ID、request hash、决策值或警告内容；
- 清理 Markdown 围栏、补造缺失 JSON 字段、重排/改写 Provider 语义响应，或人工生成中性决策协议；
- 手工创建、修改或替换 `decision_response.json`、计划、review、状态、报告、DOCX、PDF 或其他程序产物；
- 将外部结果注入程序预定格式，或从其他运行复制产物冒充本次结果；
- 删除 review/block、改写退出码、关闭 strict/质量门禁、改变冲突/直接格式策略，或降级为 rules-only/permissive；
- 超过文件/行数预算后拆分介入 ID、继续扩大补丁或再次恢复尝试。

遇到禁止项、真实产品 Bug、未实现能力或无法唯一归因的问题时，保留失败，标记 `intervention_not_eligible`，然后继续所有仍可执行的 Audit。

#### 介入资格证明

介入前必须用脱敏证据同时证明：

1. 配置的 HTTPS 地址可达；
2. 认证成功；
3. 配置模型存在并接受请求；
4. API 返回非空响应；
5. 失败可唯一定位为允许列表中的字段、参数、路径、编码或超时问题；
6. 拟修改内容不会改变 AI 语义请求/响应、决策协议、排版计划或质量结论。

只证明 Key/URL/模型“看起来正确”不够。任一条件缺少直接证据，均不得介入。诊断请求不得携带文档正文；日志只记录状态、错误类别和响应是否非空，不记录 Authorization header、Key、完整环境变量或非必要响应正文。

#### 隔离运行时与证据

符合资格后按顺序执行：

1. 冻结触发失败的目录、命令、退出码、stdout、stderr 和产物哈希；
2. 创建 `working/interventions/INT-<nnn>/runtime/`，把当前仓库 `src/` 精确复制为其 `src/`；
3. 在修改前生成 `source-before-SHA256SUMS.txt`，证明副本与当时仓库 `src/` 完全相同；
4. 只修改隔离副本，随后生成 `overlay-SHA256SUMS.txt`、完整 `patch.diff` 和 `changed-files.json`；
5. 统计实际修改文件数和有效代码行数，超限立即判为 `invalid_intervention`，不得运行该 overlay；
6. 恢复命令固定使用模块入口，并令 `PYTHONPATH=<隔离 runtime/src>;<仓库 src>`，保存最终调用形式和 runtime hash；
7. 不还原或删除 overlay；它与基线失败一起进入 Test 备份和 Audit。

目录固定为：

```text
working/interventions/
├── intervention-ledger.jsonl
└── INT-001/
    ├── trigger.md
    ├── eligibility.json
    ├── source-before-SHA256SUMS.txt
    ├── overlay-SHA256SUMS.txt
    ├── patch.diff
    ├── changed-files.json
    ├── command/
    ├── runtime/src/
    └── verification.md
```

`intervention-ledger.jsonl` 每行一个介入对象，必须记录：介入 ID、时间、阶段、脱敏失败签名、触发命令/退出码、API 正常证据、适用允许条款、修改文件和行数、前后哈希、patch 路径、语义不变声明、恢复命令/退出码/产物、成功与否及剩余限制。任何秘密都不得写入 ledger。

#### 重试与运行来源

- Dry-run 主尝试和 Apply 主尝试各最多一次；各自只有一次符合资格的恢复尝试。
- 主失败目录保持只读，恢复结果写入同阶段的 `assisted-INT-<nnn>/`，不得覆盖 `baseline/` 或先前 assisted 目录。
- Apply 主尝试必须沿用被接受 Dry-run 的 runtime、派生配置、Provider 参数和哈希。如果 Dry-run 已使用 overlay，Apply 从一开始即属于 assisted 运行。
- Apply 阶段如产生新 overlay，必须记录 Dry-run/Apply runtime 不一致，`baseline_assisted_comparable: false`；即使运行完成，也不得声称完全可复现。
- 恢复尝试再次失败后，不得继续修改或重跑；冻结证据并继续 Audit。

#### 双重状态与产物归属

所有总结必须同时保留：

- `baseline_passed | baseline_failed | baseline_blocked`；
- `assisted_passed | assisted_failed | assisted_blocked | not_run`；
- `invalid_intervention`（如适用）。

程序在 overlay 下自行返回成功，只能汇总为 `assisted_passed`。辅助成功不能关闭或降级基线 finding。基线与辅助发布文件分别原样复制到：

```text
working/final/baseline/styled.docx
working/final/assisted/INT-<nnn>/styled.docx
```

复制前后 SHA-256 必须一致；不得将 assisted 文件放入 baseline 目录。

## 5. Test 阶段：黑盒严格排版

### T0 预检

1. 记录仓库路径、运行 ID、Git 工作树状态、Python/OS/Word/LibreOffice 可用性，但不读 Git 历史。
2. 记录固定输入、模板、公共配置的绝对路径、大小、mtime 和 SHA-256；确认路径互不覆盖。
3. 保存 `wordformatter --help` 以及 `process`、`inspect-docx`、`validate-template` 子命令帮助。若未安装脚本，仅按 README 为当前进程设置 `PYTHONPATH=<repo>/src` 并使用模块入口；不得安装或升级依赖。
4. 从公开 CLI/配置和脱敏 Provider 预检日志证明：AI thinking 可显式设为 `disabled`；每批次可记录阶段、批次序号、重试、耗时、请求字节数和错误类型；runner 能以 UTF-8 实时记录 stdout/stderr，并将 Dry-run/Apply 总超时设为 `500s`。任一能力缺失即写 `formal_readiness_blocked.md` 并停止，不允许在 Test overlay 内补产品功能。
5. 使用 `inspect-docx` 分别检查三个输入和公司模板，保存 JSON、stderr 和退出码。任一包损坏、关键关系错误或无法检查均停止 Test，转 T7 冻结备份。
6. 把公开完整 refinement 原样复制到 `working/config/preflight-refinement.yaml`，保存源/副本哈希，确认 `refinement.enabled` 和 `style_fallbacks.enabled` 为真、`front_matter.components` 为空。
7. 执行：

```powershell
<CLI> validate-template `
  --template <公司模板绝对路径> `
  --template-type docx-template `
  --refinement-profile <preflight-refinement.yaml绝对路径>
```

8. 只有退出 `0`，且 JSON 同时满足 `status: passed`、`valid: true`、`template_core_valid: true`、`core_issues` 为空、`optional_issues` 为空、`refinement_coverage.uncovered_roles` 为空，才可继续。退出 `3` 或 `4` 时记录逐角色原因，不修改模板/config，不降低要求。

### T1 正文首锚点发现

修订页必须位于封面之后、原正文之前。不得猜测 source ID。

1. 从冻结的预检配置复制 `anchor-discovery-refinement.yaml`，保持组件为空。
2. 使用 `rules-only + strict + dry-run` 做一次隔离结构发现；这不是正式 AI 排版。除 Provider 外，其模板、冲突策略、直接格式策略、清理关闭和 refinement 配置应与正式运行一致。
3. 只读取该次公开运行产物中的 `raw_document.json`、`tree.json`、层级报告、review 报告和 plan，选择原正文中最早的非空、非生成、唯一有效块 ID。
4. 将候选、证据 JSON pointer、排除其他候选的理由写入 `working/review/anchor-decision.md`。无法唯一确定即停止，不猜测。

### T2 派生完整严格配置

只在 `working/config/` 中创建 `second-strict-refinement.yaml`：以冻结的完整公开配置为基线，进行本次输入所需的最小派生，不回写源文件。

必须满足：

- `refinement.enabled: true`、`strict: true`、`fail_on_unplanned_change: true`；
- 模板优先，完整 `style_fallbacks` 启用；
- `native_inventory` 的页眉页脚、脚注尾注扫描和嵌套字段破损拒绝全部开启；
- `heading_numbering`、`caption`、`cross_reference`、`toc`、`section`、`table`、`image`、`formula`、`typography`、`front_matter`、`header_footer`、`list_formatting`、`paragraph_types`、`footnote_endnote`、`appendix`、`bibliography`、`technical_content`、`micro_typography` 这 18 个配置插件全部 `enabled: true`；
- 标题编号 fallback 必须保留 1—9 级完整定义；本次极限覆盖把目录范围派生为 `levels: [1, 6]`，逐级绑定 `toc.level_1`—`toc.level_6`，但不得把列表误识别为深层标题；
- `typography` 保持注册启用；由于 `micro_typography` 是更严格的精确 span 单写者，计划中必须明确记录前者被后者安全取代，不允许两个插件改写同一文本 span；
- `micro_typography.max_layout_iterations: 3`、`render_validation: word`、语言报告和清理报告输出开启；单位使用明确的 Latin 字体策略，技术符号使用 Cambria Math，二者都只做 span 格式化、不做文本归一化；
- 文本清理、空段删除、任意规范化等可能改变业务内容的操作保持关闭；
- 封面组件 `position: document_start`；修订页组件 `position: before` 且 `anchor` 为 T1 确认的正文首锚点；
- 两个组件 `allow_sections: false`，分别设置 `component_id: cover/revision` 和 `section_role: cover/front_matter`；封面声明 `required_style_roles: [document_title, paragraph.normal, table.normal]`，修订页声明 `required_style_roles: [paragraph.normal, table.normal]`；
- `toc.insertion_anchor: body_start` 与 `section.body_start_anchor: <T1 正文首锚点>` 必须指向同一位置，禁止继续使用 `auto`；
- 启用 `section.page_numbering`：封面绑定 `component_id: cover` 且 `visible: false`，front matter 为 `lowerRoman/start: 1/visible: true`，正文为 `decimal/start: 1/visible: true`；
- `header_footer.section_overrides` 使用稳定角色 `cover/front_matter/body`，三者均 `link_to_previous: false`，且 cover 设置 `suppress_page_fields: true`；不得用冲突的 index/role 混合覆盖；
- `image.paragraph_height_policy: release_exact_for_inline`；只释放内联图片段落的 exact 行高，浮动图片保持原布局并进入复核；
- `field_update.backend: word_com`、`fallback: none`、`require_fresh_results: true`、`timeout_seconds: 180`、`export_pdf: true`；
- Provider thinking 固定为 `disabled`；该设置写入公开 Provider 配置而非 refinement 语义计划，派生配置/运行清单只记录非敏感枚举值；
- `quality.render_pdf: true`、`quality.visual_regression: true`，所有完整性/字段/包损坏阻断项开启。

再次运行带该派生配置的 `validate-template`。动态前置组件角色也必须逐项覆盖，只有 `passed/0` 才能继续。

### T3 正式严格 AI + rules Dry-run（主尝试一次，合格时恢复一次）

使用主输入、公司模板、派生配置和 `.env` 中的 OpenAI-compatible 参数。按 `process --help` 组装命令，至少固定：

```text
--recognition-mode hybrid-strict
--provider openai-compatible
--strict
--preserve-text
--style-conflict-policy replace-template-owned
--direct-formatting-policy safe
--refinement-enabled
--refinement-mode dry-run
--no-cleanup-whitespace
--no-cleanup-blank-paragraphs
--safety-level strict
--render-validation word
--field-update-backend word-com
--require-fresh-fields
--render-pdf
--json
```

主尝试输出到 `working/02-strict-dry-run/baseline/`，使用仓库原始 runtime，只执行一次。退出 `0` 或 `3` 才进入 T4。

命令执行器必须把该进程总超时固定为 `500s`，实时写 UTF-8 stdout/stderr；每 15 秒写一个 JSONL 心跳，并在剩余 60/30/10 秒写预算预警。Provider 请求元数据必须显示 `api_style: chat-completions` 和 `thinking_mode: disabled`；缺失或值不一致即停止，不接受生成的 AI 决策。

退出 `1`/`4`、Provider 调用异常或缺少关键计划/复核产物时：

1. 先冻结 baseline 失败，不得改动其中任何文件；
2. 按 4.1 的六项资格证明判断是否允许介入；
3. 不合格时记录 `intervention_not_eligible`，停止 Apply 并转 T7；
4. 合格时建立 `INT-<nnn>` overlay，只执行一次恢复 Dry-run，输出到 `working/02-strict-dry-run/assisted-INT-<nnn>/`；
5. 恢复运行退出 `0` 或 `3` 才进入 T4；再次失败立即停止 Apply，不得创建第二个 Dry-run 修补尝试。

若 T3 使用 assisted 结果继续，T4/T5 必须明确锁定该 `INT-<nnn>`、runtime hash 和来源目录；不得把它称为 baseline。

### T4 Dry-run 人工运行复核

逐项读取本次生成的 `review_items.json`、HTML review、层级报告、语义决策、style binding、宏观 render plan、refinement plan、冲突/能力/验证报告。创建 `working/review/dry-run-review.md`，每个复核项必须包含：ID、来源阶段、source ID、原始证据、拟执行操作、风险、裁决和证据路径。

人工复核只能决定是否允许既有计划继续，不能修改输入、代码或计划产物。存在不能由报告唯一、安全裁决的项时，不执行 Apply。

另外创建 `working/review/capability-coverage.md` 和 `.csv`，执行以下覆盖门禁：

1. `document_refinement_plan.json.enabled_plugins` 必须精确覆盖 `object_identity` 加上述 18 个配置插件；缺少任何一个都停止 Apply。
2. 分别枚举宏观计划中的题目、Heading 1—6、正文、模板样式绑定和直接格式控制，以及每个 refinement 插件的 intents、review items 和输入对象计数。
3. 每个插件至少满足一个条件：存在可追踪 intent；存在由严格策略产生的 review/block 证据；或通过本次 `raw_document.json`/`tree.json` 唯一证明固定输入没有该类对象。`typography` 可用“被 `micro_typography` 明确取代”的计划指标证明覆盖。
4. 如果输入存在匹配对象但插件没有 intent、review 或明确的 preserve 结论，标记 `capability_gap` 并停止 Apply。
5. 输入确实缺少某类对象时记录 `not_exercised_input_absent`，不得宣称该能力已经通过端到端验证；只允许将总体结论标为覆盖不完整或需要复核。
6. “极限展示”不等于允许破坏原文：所有 cleanup/normalize/delete 能力保持关闭，并作为安全边界接受审计。

### T5 正式严格 Apply（主尝试一次，合格时恢复一次）

使用与被 T4 接受的 Dry-run 完全相同的输入、模板、Provider、模型参数、派生配置、runtime hash 和严格选项，只把 `--refinement-mode` 改为 `apply`：

- 接受的是 baseline Dry-run 时，主 Apply 输出到 `working/03-strict-apply/baseline/`；
- 接受的是 assisted Dry-run 时，主 Apply 输出到 `working/03-strict-apply/assisted-INT-<同一ID>/`，并继续使用同一 overlay。

Apply 外层进程总超时同样固定为 `500s`；Word COM 子阶段建议上限 `180s`。总超时或子阶段超时均只保留失败并进入备份/Audit，不增加时限重跑。

保存完整命令、退出码和全部产物。退出 `0` 可进入 T6；退出 `3` 仅在所有 review item 有完整证据和裁决时进入 T6，但总体状态不得擅自改为 `passed`。

主 Apply 退出 `1`/`4`、Provider 调用异常或关键产物缺失时，冻结该主尝试并重新执行 4.1 资格证明：

1. 产品功能、字段/PDF 后端、编译、refinement 或质量门禁失败均不具备介入资格；
2. 只有新的机械性接入不匹配才能建立下一个 `INT-<nnn>` overlay；新 overlay 必须从被 T4 接受的 runtime 精确复制，再叠加本次最小补丁；
3. 恢复 Apply 写入新的 `working/03-strict-apply/assisted-INT-<nnn>/`，最多一次；
4. Apply 使用了不同于 Dry-run 的 runtime 时，强制记录不可完全比较/复现；
5. 恢复失败后不得继续重试，直接进入 T6/T7 保存失败事实。

### T6 Test 结果只读校验

1. 核对 `run_result.json`、发布状态、最终 DOCX、PDF、field/layout/visual/style/refinement/quality 报告，以及 `pre_finalize_integrity_report.json`、`post_finalize_integrity_report.json`、综合完整性报告和 `workflow_events.jsonl` 一致；失败时还要核对 `failure_report.json` 是否保留最初异常链。
2. 请求了 PDF 而 PDF 缺失时，即使总状态为通过也记录失败。
3. 比较被接受的 Dry-run 与 Apply 的输入/模板/config/runtime hash、计划摘要、语义角色序列、style binding、operation 序列和可用 AI 决策 hash。任何无法解释的漂移记为失败，不重跑；runtime 不一致必须单独标记为不可完全复现。
4. 按 `capability-coverage.csv` 核对每个计划 intent 都有成功、正确阻断或明确未执行记录；对每个实际执行 operation 反向找到唯一 intent，禁止未计划效果。
5. 每个成功运行的唯一 `styled.docx` 只允许按来源原样复制到 `working/final/baseline/` 或 `working/final/assisted/INT-<nnn>/`；复制前后 SHA-256 必须一致。不得打开、更新字段、重新保存或跨来源目录替换。
6. 写 `working/execution-summary.md`：状态、终止阶段、命令退出码、所有输入/模板/config/DOCX/PDF 路径与哈希、未解决项、宏观/微观能力覆盖计数和备份前产物清单。
7. 总结必须增加并填写：`intervention_used`、`intervention_ids`、`baseline_status`、`assisted_status`、`final_docx_provenance`、`runtime_source_hash`、`baseline_assisted_comparable`、`intervention_policy_valid`。没有介入时也要写 `intervention_used: false` 和 `assisted_status: not_run`。

### T7 冻结与备份

无论 Test 成功、复核、阻断或失败都执行：

1. 写完 `working/` 后冻结，不再修改。
2. 一次性复制整个 `working/` 到空的 `backup/snapshot/`。
3. 对 snapshot 全部文件按相对路径稳定排序生成 `backup/SHA256SUMS.txt`。
4. 比较 working 与 snapshot 的相对路径、文件数、字节数和 SHA-256，写 `backup/backup-verification.md`。
5. 备份不完整不能开始“通过型”审计结论，但仍可审计已有证据并记录缺口。

## 6. Audit 阶段：白盒、OOXML 与逐页视觉全效果审计

Audit 只能在 T7 后开始。先读取 `full-test/CURRENT_STATE_FULL_AUDIT_PLAN.md`，执行其中与本次运行及当前程序效果有关的总体审计和节点审计；本节是额外的强制“计划 → 文件事实 → 人眼视觉”闭环，优先级不得降低。

### A0 审计基线

1. 记录审计环境、源码提交/工作树、依赖、Word、LibreOffice、PDF 和图片工具版本。
2. 验证 Test snapshot 清单，重新计算全部哈希。
3. 冻结主输入、组件、模板、派生配置、Dry-run、Apply、最终 DOCX/PDF 的路径和 SHA-256。
4. 如果无最终 DOCX，仍完成能够执行的合同、计划、失败传播和报告一致性审计；视觉落地项标为“因无发布文件不可验证”，不得伪造通过。
5. 如发生介入，冻结并读取 `intervention-ledger.jsonl`、每个 overlay/patch/manifest 和 baseline/assisted 目录；不得先看辅助成功就忽略基线失败。

### A1 建立“每个效果”清单

从代码注册表、公开配置、模板 profile/catalog、语义决策、宏观 render plan、refinement plan、执行审计和质量报告联合枚举本次可能产生的所有效果。不得只列成功报告中已有的效果，以防漏报未注册/未执行功能。

至少包含：

- 题目、Heading 1—6、正文和特殊段落的模板绑定；
- 标题编号及重启规则；
- 图/表/公式题注、SEQ、书签、REF/PAGEREF；
- 目录标题、各级目录字体/字号/缩进/点引导符/页码/超链接；
- 表格样式、边框 preset、宽度、列宽、单元格边距、字体、对齐、表头、重复表头、跨页；
- 图片尺寸、纵横比、DPI、段落对齐/间距、与题注同页，以及固定段落高度是否遮挡；
- 封面、修订页导入顺序、内容/关系/媒体/表格完整性和样式角色；
- 分节、纸张、方向、页边距、版心、栏、分页、页码格式/起始值；
- 页眉页脚、首页不同、奇偶页不同、节间链接与字段；
- 列表、附录、脚注、尾注、参考文献；
- OMML 公式、代码空白、单位、上下标、希腊字母/技术符号和字体槽；
- 保守微排版、文本清理关闭项和所有“应保持不变”的业务内容；
- 字段更新、PDF 导出、布局/视觉/完整性门禁和发布。

生成 `05-effect-verification/effect-inventory.csv` 和 `.md`。每行包含：effect ID、功能、source ID/对象、配置来源、模板/fallback 来源、预期操作、计划 operation ID、执行状态、OOXML 证据、Word 视觉证据、结论、finding ID。

### A2 输入—输出结构与内容差异

1. 只读解包主输入、两个组件、模板和最终 DOCX 到审计目录，列出 parts、关系、Content Types、styles、numbering、settings、headers/footers、footnotes/endnotes、media、fields、bookmarks、sections 和对象计数。
2. 建立顺序感知内容清单，核对主输入与两个组件的可见文本、表格单元格、图片媒体、公式、脚注尾注是否完整进入输出；允许变化必须能映射到计划 operation。
3. 比较 `styles.xml`/catalog 和实际段落、字符、表格 style 引用，证明模板绑定或 configured fallback 的实际物化来源。不得只因为样式定义存在就判定对象已使用。
4. 比较段落直接格式、行高、图片锚点、表格 geometry、分节属性、页眉页脚关系、字段指令和书签，标记任何未计划变化。
5. 对 DOCX 保存前后可能产生的正常包级差异单独分类，不把时间戳/排序噪声误报为业务效果。

### A3 Word 权威渲染与逐页检查

真实 Word 人眼效果以 **Windows Word COM 只读导出的 PDF** 为主证据：

1. 优先使用程序生成且字段新鲜的 PDF；另以最终 DOCX 的只读副本打开 Word（`ReadOnly=True`、不加入最近列表、不保存），独立 `ExportAsFixedFormat` 到 `03-word-render/pdf/`。禁止 `Save`/`SaveAs` 回写 DOCX。
2. 记录 Word 导出前后 DOCX SHA-256，必须不变。比较程序 PDF 与独立 Word PDF 的页数、页面尺寸、文本提取和页面图像差异。
3. 将权威 PDF 每页渲染为 PNG（建议 150—200 DPI），逐页以 100% 视图检查；页面很多也不得只抽样。可制作 contact sheet 辅助导航，但不能替代逐页检查。
4. 每个视觉发现保存原始整页 PNG和最小证据裁剪，文件名含页码与 finding ID；报告必须引用页码、对象/source ID（可定位时）、截图路径和预期值。
5. 必查：截断、重叠、字形缺失、字体替代、行距/段距异常、孤行、异常空白、错误分页/分节、表格越界/断裂、固定高度裁切、图片遮挡/变形/低清、题注分离、页眉页脚串节、页码错误、TOC/字段陈旧。
6. baseline 与 assisted DOCX/PDF 必须分别渲染、分别存证；所有 assisted 页面、截图、裁剪和 finding 均在文件名及报告中标记介入 ID，禁止混入 baseline 证据目录。

如果 Word COM 不可用，不能把 LibreOffice 渲染称为真实 Word 通过；相关结论标为 `unverified_environment`，但继续结构和替代渲染检查。

### A4 交叉渲染与可移植性

使用文档检查工具提供的隔离 LibreOffice 渲染流程，从同一最终 DOCX 生成第二套 PDF/PNG，逐页比较 Word 结果。记录：

- 页数、分页点、纸张尺寸和方向差异；
- 字体替代、行高、表格换行、图片位置、字段显示差异；
- Word 正确但 LibreOffice 偏差、两者都错误或环境无法验证。

跨渲染器差异是兼容性证据，不得覆盖 Word 权威结论。字段/目录可能因 LibreOffice 更新策略不同而陈旧，必须结合 OOXML 字段和 Word PDF 判断。

### A5 计划值—实际 OOXML—视觉效果逐项核验

对 effect inventory 每一行执行三层校验：

1. **计划层**：semantic role、模板/fallback 绑定、operation 参数、依赖顺序和预期 effects 是否明确且无冲突；
2. **文件层**：最终 OOXML 的实际 style ID、字号、字体槽、间距、缩进、编号、边框、宽度、行高、section/header/footer/field 等是否与计划一致；
3. **视觉层**：Word 页面中是否实际呈现，并与相邻内容协调、无裁切/重叠/异常留白。

结论只能是 `verified_passed`、`verified_failed`、`not_executed_as_planned`、`not_applicable`、`unverified_environment` 或 `evidence_missing`。程序报告写“成功”不能替代文件层和视觉层证据。

### A6 重点人眼验收清单

逐页并跨页验证：

1. 封面确为第一页，元素无裁切；修订页完整位于封面后、正文前；正文首块无丢失或重复。
2. 目录与正文分节正确；前置页和正文的页码格式、起始值、首页/奇偶页眉页脚及节间链接符合配置。
3. 标题层级在字形、字号、粗细、间距、分页和编号上有稳定递进；宏观模板样式没有被微处理覆盖。
4. 所有表格逐表核对样式、边框、宽度、列宽、表头、单元格内边距、垂直/水平对齐、换行和跨页；固定行高不得截字。
5. 所有图片逐图核对尺寸、比例、清晰度、版心、段落行高和题注配对；特别寻找“段落固定高度导致图片被遮挡”的场景，并用截图和 OOXML 行高证据证明结论。
6. 所有图表/公式题注和正文引用逐项核号；字段必须可更新、无 `Error!`、无重复书签、无断链。
7. 公式 OMML、代码空白/换行、单位、上下标和技术符号无字符变化、乱码、回退字体或基线错位。
8. 列表没有误识别为标题；附录、脚注尾注和参考文献顺序/编号/样式无破坏。
9. 全文没有内容丢失、重复、无计划改写、异常空页、大块空白、对象重叠或不可解释的布局漂移。

### A7 当前程序边界与失败传播

按照 `CURRENT_STATE_FULL_AUDIT_PLAN.md` 核对与本次运行有关的 CLI、配置、模板校验三态、AI Provider、决策、样式绑定、计划冲突、编译、refinement 插件、字段终结、PDF、质量聚合和发布节点。特别验证：

- 核心模板角色缺失不能由 fallback 替代；
- 未提供 refinement 时扩展覆盖未证明为 `review_required/3`；完整启用且逐角色覆盖为 `passed/0`；无效配置/映射为 `blocked/4`；
- 预检状态降级没有放宽 Apply 对实际使用角色的严格绑定；
- 总状态、退出码、DOCX/PDF 是否存在和各质量报告一致，不能假通过。

只报告当前支持、部分支持、不支持、环境未验证或验证失败，不写路线图、排期和修复代码。

### A7.1 局部介入专项审计

如 `intervention_used: true`，在 `07-intervention-audit/` 完成以下检查；未介入时创建 `no-intervention.md` 说明：

1. 逐文件核对 overlay 与介入时仓库 `src/`，确认除登记 `patch.diff` 外完全一致；验证两个 SHA-256 清单和复制基线。
2. 独立统计修改文件与有效代码行，确认每个介入不超过 2 文件/20 行，且没有用多个 ID 规避预算。
3. 按禁止域检查 diff：不得触及 AI prompt/语义决策、模板/样式、宏观操作、refinement、编译、字段/PDF、质量、状态、发布或产物生成逻辑。
4. 验证所有变更均是一对一机械兼容映射；无法证明原始请求/响应文本和值完全不变时，将该介入标为 `invalid_intervention`。
5. 核对 baseline 失败、eligibility 证据和 assisted 恢复的时间顺序，确认没有先修改后补写资格证明。
6. 扫描 Test snapshot，确认没有手工生成/修改 `decision_response.json`、计划、review、状态、DOCX、PDF 或报告，没有从其他运行复制产物。
7. 比较 baseline 与 assisted 可用的输入、配置、Provider 设置、AI 请求、原始响应、决策、计划、operation 和输出 hash；无法比较的字段明确标为证据缺口。
8. 验证恢复次数：Dry-run/Apply 各不超过一次；验证原失败未覆盖、恢复目录与介入 ID 唯一对应。
9. 验证秘密未进入 ledger、patch、命令、stdout/stderr、报告或截图；只允许记录变量是否存在。
10. 生成 `intervention-audit.md` 和机器可读 JSON，给出每个介入的 `valid | invalid | unverified`、语义等价结论、基线影响和辅助结果可信度。

辅助成功不得关闭基线 finding。最终报告必须分别描述“原程序当前状态”和“最小兼容介入后的可完成状态”；若介入无效，辅助 DOCX仍可作为取证对象，但不能作为程序通过证据。

### A8 发现项与最终报告

每条发现至少包含：唯一 ID、严重度、功能/effect ID、预期契约、实际观察、source/object、页码、复现方式、退出码/报告状态、OOXML JSON pointer/XPath、整页截图、裁剪图、影响和置信度。视觉判断不能只有“看起来不对”，必须给出可定位证据。

最终生成：

- `FINAL_SECOND_FORMATTING_VISUAL_AUDIT.md`：总体结论、Test 状态、计划落地率（分母为 effect inventory，不使用模糊模板覆盖率）、核心阻断、逐域结论和证据链接；
- `AUDIT_COMPLETION_CHECKLIST.md`：逐页、逐表、逐图、逐题注、逐引用、逐 section、逐 effect 完成计数，未检查项必须说明原因；
- 功能—effect—计划—OOXML—视觉证据矩阵；
- 输入/输出内容与对象守恒矩阵；
- Word/程序 PDF/LibreOffice 三方渲染比较；
- findings JSON、CSV 和 Markdown；
- 局部介入合法性、baseline/assisted 差异及双重状态矩阵；
- 审计目录全部文件的 `SHA256SUMS.txt`。

结论中明确区分：

- “程序计划正确且 Word 视觉已验证”；
- “程序报告成功，但 OOXML 或视觉未落实”；
- “程序正确阻断”；
- “受环境限制未验证”；
- “证据缺失，不能判定”。
- “原程序基线失败，但隔离兼容介入后完成”；
- “介入无效，辅助成功不能作为通过证据”。

不得因大多数页面正常而忽略少量失败对象，也不得因发现缺陷而修改 DOCX 后重新截图。

## 7. 局部介入政策验收场景

执行者必须按下列场景判定，不得以辅助运行最终是否成功倒推介入资格：

| 场景 | 必须采取的动作与结论 |
| --- | --- |
| 基线无需介入即可完成 | 保持原严格 Dry-run/Apply 各一次主尝试；`intervention_used: false`、`assisted_status: not_run`。 |
| 环境变量别名或已支持 API 风格名称不匹配 | 六项资格证据齐全后，可在隔离 runtime 内做一对一别名映射，并执行一次 assisted 恢复。 |
| 同一响应文本位于等价字段 | 只有能证明提取前后文本逐字节相同，才允许做一对一字段读取兼容；不得清洗、解析修复或重写文本。 |
| Provider 返回空响应、非法语义 JSON、Markdown 围栏或缺失业务字段 | `intervention_not_eligible`；不得补字段、清理围栏、重写响应或伪造决策。 |
| 识别、样式绑定、宏观排版、refinement、编译、字段、PDF、质量门禁或发布失败 | `intervention_not_eligible`；保留为基线 finding，继续执行仍可完成的 Audit。 |
| 程序结果文件缺失 | 不得人工生成、复制或注入预定产物；按失败或证据缺失记录。 |
| 拟议或累计补丁超过每项 2 个文件或 20 行有效代码 | 停止介入并标记政策不满足；不得拆分介入 ID 规避预算。 |
| 日志中发现秘密泄漏 | 先在后续引用和汇总中脱敏并登记泄漏事实；不得把原秘密复制进 ledger、补丁、报告或截图，也不得以此授权修改产品代码。 |
| assisted 恢复再次失败 | 立即停止修改和重跑，冻结证据，继续所有仍可执行的 Audit。 |
| assisted 恢复成功 | 同时输出基线失败/阻断和辅助成功两套结论；只可称 `assisted_passed`，不得关闭基线 finding。 |
| 补丁合法性或语义等价无法证明 | 标记 `invalid_intervention` 或 `unverified`；即使生成了 DOCX，也不得作为原程序通过证据。 |

## 8. 完成标准

只有同时满足以下条件，任务才算完整执行（不等于程序一定通过）：

- Test 先使用当前程序公开能力执行 baseline；正式 strict Dry-run/Apply 各至多一次主尝试，并且仅在资格完整时各至多一次 assisted 恢复；
- 任何局部介入都只发生在输出目录的隔离 runtime，满足 2 文件/20 行预算，并具有完整 ledger、diff、哈希和资格证据；
- baseline 与 assisted 状态、运行时、产物和视觉证据完全分离，辅助成功没有覆盖基线失败；
- Test 全部产物独立冻结、备份、哈希核对；
- Audit 使用冻结备份，不修改或重跑排版；
- 最终 DOCX 存在时，Word 权威 PDF 的每一页均完成人眼检查；
- 每个计划/执行效果均有计划层、文件层和视觉层结论，或明确不可验证原因；
- 所有表格、图片、题注、引用、section 和页面均有计数闭环；
- 视觉发现保留整页与裁剪图片证据；
- 报告只描述当前状态与边界，不包含修复、发展路线或未来目标；
- 第一次测试和审计目录未被读取为结论替代、未被覆盖或改写。
