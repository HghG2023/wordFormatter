# Codex 执行 Prompt：WordFormatter 全量排版边界测试与当前状态审计

## 你的角色与唯一任务

你是本项目的验收与审计执行者。请先在仓库根目录运行 WordFormatter，对 `full-test/input-file/` 中的三个 DOCX 执行一次最严格的公司模板排版边界测试，并由你完成本次运行所需的全部人工校验；排版运行完成并冻结备份后，再执行本文件指定的当前状态审计计划。

本任务只验证当前程序状态，不做功能开发。排版阶段禁止读取实现代码；后续审计阶段可以按照独立审计计划只读检查代码和测试。两个阶段都禁止修改代码、默认配置、原始输入和排版结果，也禁止人工修复结果。

关联审计计划：`full-test/CURRENT_STATE_FULL_AUDIT_PLAN.md`

即使程序阻断、失败或没有生成最终 DOCX，也必须保留证据、完成备份并如实报告；这属于有效的边界测试结果。

## 不可违反的边界

1. 第 1—8 阶段是 README-only 黑盒排版测试，只允许把以下内容作为产品使用依据：
   - 仓库根目录的 `README.md`；
   - README 命令示例明确使用的 `examples/refinement/full-micro-architecture.yaml`；
   - `wordformatter --help` 及相关子命令的 `--help`；
   - 本次运行产生的 JSON、HTML、DOCX、PDF、图片和日志。
2. 第 1—8 阶段禁止打开或搜索 `src/`、`tests/`、Git 历史、历史审计、实施计划以及其他实现说明。不得通过源代码推断排版行为。
3. 第 1—8 阶段可以按照 README 运行 `python -m document_engine.cli.main`，但这只是调用公开 CLI，不代表允许读取 `src/`。第 9 阶段的只读事实来源改由关联审计计划约束。
4. 禁止修改任何项目代码、原始 DOCX、原始 refinement 示例、README、`.gitignore` 和最终生成的 DOCX。
5. 只允许在本次测试的 `working/config/` 中创建派生配置；不得覆盖公共示例。
6. 禁止在 Word、LibreOffice 或其他编辑器中手工编辑任何输入或输出 DOCX。视觉校验必须是只读的。
7. 不得把失败或复核项通过降低严格度、切换宽松模式、更换冲突策略、关闭质量门禁、手工改文档或反复重跑来消除。
8. 正式 AI Dry-run 最多一次，正式 Apply 最多一次。锚点发现运行是独立的规则模式结构检查，不算正式 AI 运行。
9. `.env` 只允许在当前进程中静默解析。禁止打印文件内容、API Key、完整环境变量列表，禁止把密钥写入命令行、配置、日志、总结或备份。
10. 必须先完成或终止排版流程并冻结一次性备份，再开始第 9 阶段；不得在排版过程中混入代码审计，也不得用审计发现修改后重跑排版。

## 固定输入和用途

从仓库根目录解析绝对路径，不依赖调用者当前目录。以下三个输入都必须视为只读：

| 用途 | 固定路径 |
|---|---|
| 主体正文，也是 `process --input` 的唯一输入 | `full-test/input-file/排版测试文件-只正文.docx` |
| 封面，插入最终文档最前方 | `full-test/input-file/排版测试文件-只封面.docx` |
| 额外修订页，插入封面之后、原正文之前 | `full-test/input-file/排版测试文件-只额外修订页.docx` |

公司模板的工作路径固定为：

`templates/enterprise-tamplate/enterprise_tamplate.docx`

如果工作路径不存在，只允许从下面的本地归档复制恢复：

`useless/templates/enterprise-tamplate/enterprise_tamplate.docx`

恢复时必须复制，禁止移动、删除或改写归档副本。恢复后用 `git check-ignore -v --no-index` 验证工作模板仍被忽略；若归档不存在、复制失败或工作模板未被忽略，立即阻断。不要修改 `.gitignore`。

## 输出结构

首先创建一个全新的时间戳运行根目录，时间戳使用本地时间 `yyyyMMdd-HHmmss`：

```text
full-test/output/full-formatting-boundary-<时间戳>/
├── working/
│   ├── 00-preflight/
│   ├── 01-anchor-discovery/
│   ├── 02-strict-dry-run/
│   ├── 03-strict-apply/
│   ├── config/
│   ├── review/
│   ├── final/
│   └── execution-summary.md
└── backup/
    ├── snapshot/
    ├── SHA256SUMS.txt
    └── backup-verification.md
```

要求：

- 先用 `git check-ignore -v --no-index full-test/output/probe.txt` 验证该输出区域被忽略；验证失败则在已创建的运行目录中记录阻断原因，不修改忽略规则。
- 每个 `process` 调用必须使用不同且为空的输出根，禁止多个运行共享同一输出目录。
- 不得根据整个项目中所谓“最新”运行选择结果。每一步只能在该步骤自己的输出根中定位产物，并要求关键结果唯一。
- `working/` 是唯一需要备份的数据源；不得把包含 `backup/` 的父目录复制到 `backup/snapshot/`，以免递归备份。

## 固定状态和终止策略

CLI 状态按 README 解释：

| 退出码 | 状态 | 本任务处理方式 |
|---:|---|---|
| `0` | `passed` / `prepared` | 继续下一阶段 |
| `3` | `review_required` | 逐项人工检查；证据足以安全裁决时记录结论，否则以 `review_required` 终止 |
| `4` | `blocked` | 立即停止后续排版，进入总结和备份 |
| `1` | `failed` | 立即停止后续排版，进入总结和备份 |

任何命令异常、关键报告缺失、关键报告不唯一、输入哈希变化、派生配置哈希变化、秘密泄漏风险或无法唯一确定锚点，都按阻断处理。

终止后禁止：

- 改用 `hybrid-permissive`；
- 将正式运行改成 `rules-only`；
- 将 `style-conflict-policy` 改成 `replace-template-owned`；
- 关闭 `--strict`、文本保真、字段新鲜度、Word 渲染或 PDF 输出；
- 修改输入、模板、结果或代码后重试；
- 进行第二次正式 Dry-run 或 Apply。

无最终 DOCX 是允许的边界结果，不得伪造或从其他运行目录借用结果。

## 命令执行与证据记录规则

1. 所有命令从仓库根目录执行。
2. 优先使用已安装的 `wordformatter`。如果 `Get-Command wordformatter` 不存在，按 README 仅为当前 PowerShell 进程设置 `PYTHONPATH=<仓库根目录>/src`，然后使用 `python -m document_engine.cli.main`。两者都无法显示 `--help` 时阻断；不要安装、升级或修改依赖。
3. 把最终选定的 CLI 调用形式写入 `working/00-preflight/cli-invocation.txt`。
4. 每个关键命令都要记录：阶段、脱敏后的完整命令、开始与结束时间、退出码、标准输出文件和标准错误文件。
5. API Key 只能通过环境变量传递，不得出现在 `--provider-config`、命令文本或报告中。不要运行会输出所有环境变量的命令。
6. 如果程序意外在输出中写出 API Key，立即对外可读日志进行原位脱敏，在总结中仅记录“发生秘密脱敏”，不得复制或复述秘密。
7. `--json` 的标准输出必须保存为 UTF-8 文件；同时仍以生成的 `run_result.json` 和质量报告为状态事实，不凭终端最后一行猜测结果。

## 第 1 阶段：预检

在执行任何排版前完成以下事项：

1. 创建完整输出结构，并把仓库绝对路径和运行 ID 写入 `working/00-preflight/run-context.md`。
2. 记录初始 `git status --short`。允许读取状态，但禁止查看 Git 历史、切换分支、暂存、提交、还原或清理文件。
3. 验证三个输入存在，扩展名为 `.docx`，并且解析后的绝对路径互不相同。
4. 检查公司模板：目标存在则直接使用；目标缺失时按前述规则从归档复制恢复并验证忽略状态。
5. 为三个输入和公司模板记录绝对路径、字节数、最后修改时间和 SHA-256，保存为 `working/00-preflight/input-manifest.json`。后续阶段结束时重新核对哈希。
6. 静默加载仓库根目录 `.env`，只验证下面四个变量存在且去除首尾空白后非空，不记录它们的值：
   - `WORDFORMATTER_AI_PROVIDER`
   - `WORDFORMATTER_AI_API_KEY`
   - `WORDFORMATTER_AI_MODEL`
   - `WORDFORMATTER_AI_BASE_URL`
7. `WORDFORMATTER_AI_PROVIDER` 必须能够按公开 CLI 选择 `openai-compatible`；本测试的正式运行固定使用 `--provider openai-compatible`。若现有公开接口无法消费这些参数，不得读代码寻找方法，直接阻断并记录公共使用面不足。
8. 保存以下公开帮助文本及退出码：
   - `wordformatter --help`
   - `wordformatter process --help`
   - `wordformatter inspect-docx --help`
   - `wordformatter validate-template --help`
9. 以只读方式分别执行 `inspect-docx`，输出到：
   - `working/00-preflight/body-inspection.json`
   - `working/00-preflight/cover-inspection.json`
   - `working/00-preflight/revision-inspection.json`
   - `working/00-preflight/template-inspection.json`
10. 在模板预检前，把公开完整 refinement 示例原样复制为：

    `working/config/preflight-refinement.yaml`

    保存源示例和副本的 SHA-256，确认副本的 `refinement.enabled`、`style_fallbacks.enabled` 为 `true`，并确认 `front_matter.components` 仍为空。此时不得派生前置页配置。
11. 使用该冻结副本执行公司模板验证，并捕获标准输出、标准错误和退出码：

```powershell
<CLI> validate-template `
  --template <公司模板绝对路径> `
  --template-type docx-template `
  --refinement-profile <working/config/preflight-refinement.yaml绝对路径>
```

12. 读取模板验证 JSON 中的 `status`、`valid`、`template_core_valid`、`core_issues`、`optional_issues` 和逐角色 `refinement_coverage`：
    - 只有 `passed`、`valid: true` 且退出码 `0` 才通过本次全功能严格预检；
    - `review_required`/`3` 表示完整 refinement 未能证明扩展角色覆盖，本次测试在预检阶段停止并记录全部未覆盖角色；
    - `blocked`/`4` 表示核心样式缺失、显式映射错误或 refinement/fallback 无效；
    - 不得删除 fallback、改用不带 refinement 的校验、降低严格度或修改模板来获得通过。
13. 任一检查失败都终止正式排版，但仍执行“总结与备份”。

## 第 2 阶段：发现原正文首锚点

额外修订页需要一个来自原正文的精确锚点。不得猜测或手写虚构 ID。

1. 把已经校验并冻结的 `working/config/preflight-refinement.yaml` 原样复制为：

   `working/config/anchor-discovery-refinement.yaml`

2. 确认两个副本的 SHA-256 相同，且 `front_matter.components` 为空。只能修改后续派生副本；不得回写公开示例或冻结的预检配置。
3. 使用主体正文、公司模板和该副本执行一次隔离的规则模式严格 Dry-run：

```powershell
<CLI> process `
  --input <正文绝对路径> `
  --template <公司模板绝对路径> `
  --template-type docx-template `
  --output <working/01-anchor-discovery绝对路径> `
  --recognition-mode rules-only `
  --provider rule-only `
  --strict `
  --preserve-text `
  --direct-formatting-policy safe `
  --style-conflict-policy block `
  --refinement-enabled `
  --refinement-profile <anchor-discovery-refinement.yaml绝对路径> `
  --refinement-mode dry-run `
  --no-cleanup-whitespace `
  --no-cleanup-blank-paragraphs `
  --safety-level strict `
  --json
```

4. 只在 `working/01-anchor-discovery/` 中定位本次生成的 `raw_document.json`、`tree.json`、`run_result.json` 和 refinement 报告。
5. 从原始文档块中选择最早的、非空的、非生成型的有效块 ID：
   - 必须明确属于主体正文输入；
   - 必须可以被 `before` 位置引用；
   - 原始文档事实和文档树必须对其身份一致；
   - 不得选择生成节点、封面节点、空段落占位或推测出来的 ID。
6. 把候选列表、排除理由、最终锚点和文件内证据位置写入 `working/review/anchor-selection.md`。
7. 没有候选、出现多个同等候选、两个报告相互矛盾或无法证明锚点来自原正文时，立即阻断，不进入 AI Dry-run。

## 第 3 阶段：生成并冻结本次派生配置

1. 再次从公共示例复制一个独立副本：

   `working/config/full-test-refinement.yaml`

2. 只在该副本中应用以下变更，其他完整微观增强配置保留公共示例的原值：

```yaml
refinement:
  enabled: true
  mode: apply
  strict: true
  fail_on_unplanned_change: true

  front_matter:
    enabled: true
    metadata: {}
    components:
      - source_docx: '<封面绝对路径>'
        position: document_start
        required_style_roles: [document_title, paragraph.normal]
        allow_sections: false
      - source_docx: '<修订页绝对路径>'
        position: before
        anchor: '<第 2 阶段确认的正文首锚点>'
        required_style_roles: [paragraph.normal, table.normal]
        allow_sections: false

  micro_typography:
    enabled: true
    safety_level: conservative
    preserve_business_content: true
    require_exact_change_manifest: true
    cleanup:
      spaces: {enabled: false}
      tabs: {enabled: false}
      blank_paragraphs: {enabled: false}

  field_update:
    backend: word_com
    fallback: none
    require_fresh_results: true
    timeout_seconds: 120
    export_pdf: true

  quality:
    fail_on_broken_reference: true
    fail_on_duplicate_bookmark: true
    fail_on_field_error_text: true
    fail_on_package_damage: true
    render_pdf: true
    visual_regression: true
```

3. Windows 绝对路径在 YAML 中使用单引号，或统一转换为正斜杠，避免反斜杠转义。
4. 保留公共示例中的模板优先、标题编号、题注、交叉引用、目录、样式降级、表格、图片、分节、页面设置、页眉页脚、列表、附录、参考文献、脚注尾注、公式、代码、单位和技术符号配置。
5. 不得启用会删除或归一化原文文本的清理选项。
6. 记录派生配置 SHA-256、最终锚点和两个组件 SHA-256，保存为 `working/config/config-lock.json`。
7. 从此刻起冻结派生配置。正式 Dry-run 和 Apply 必须使用同一个文件和同一个 SHA-256；任何变化都阻断。

## 第 4 阶段：正式 AI + 规则严格 Dry-run

只执行一次以下等价命令。`<CLI>` 使用预检中冻结的调用形式，所有路径使用绝对路径：

```powershell
<CLI> process `
  --input <正文绝对路径> `
  --template <公司模板绝对路径> `
  --template-type docx-template `
  --output <working/02-strict-dry-run绝对路径> `
  --recognition-mode hybrid-strict `
  --provider openai-compatible `
  --strict `
  --preserve-text `
  --direct-formatting-policy safe `
  --style-conflict-policy block `
  --refinement-enabled `
  --refinement-profile <full-test-refinement.yaml绝对路径> `
  --refinement-mode dry-run `
  --micro-typography `
  --no-cleanup-whitespace `
  --no-cleanup-blank-paragraphs `
  --safety-level strict `
  --render-validation word `
  --field-update-backend word-com `
  --require-fresh-fields `
  --render-pdf `
  --review-report <working/review/strict-dry-run-review.html绝对路径> `
  --json
```

运行前确认 AI Key 只存在于环境变量。不要把 Key 作为参数传入。运行后立即：

1. 保存退出码、标准输出、标准错误和耗时。
2. 在该阶段输出根内要求 `run_result.json` 唯一，并读取其状态。
3. 核对派生配置、三个输入和模板的 SHA-256 未变化。
4. 退出码为 `1` 或 `4` 时，不执行 Apply。
5. Dry-run 本身不发布最终 DOCX，因此不得仅因 Dry-run 没有 PDF 而判失败；PDF 强制要求适用于 Apply。

## 第 5 阶段：Dry-run 人工复核

由你逐项检查本次 Dry-run 产生的：

- `run_result.json`；
- `review_items.json`；
- `review_report.html`；
- `document_refinement_plan.json`；
- `refinement_validation_report.json`；
- 层级、样式绑定、完整性及其他实际生成的质量报告。

创建 `working/review/dry-run-review.md`，至少包含：

- Dry-run 状态、退出码和报告清单；
- 每个 review item 的稳定 ID、类别、原始 source/block ID、证据摘要、风险等级和你的裁决；
- refinement 计划是否只包含已配置操作；
- 封面和修订页的组件路径、顺序和锚点是否正确；
- 是否存在文本改写、未计划清理、未知样式覆盖、无法证明安全的直接格式变化；
- 是否允许进入 Apply，以及具体依据。

复核规则：

- 必须覆盖全部 review item，不能只抽样。
- 可以依据本次报告裁决明确且不改变业务内容的项目。
- 任何仍需业务选择、证据不足、可能改写正文、可能丢失对象或可能破坏模板宏观样式的项目，都保持未解决并终止。
- 不得修改输入、模板、配置、代码或报告来制造“通过”。

## 第 6 阶段：正式严格 Apply

只有 Dry-run 退出码为 `0`，或退出码为 `3` 且全部项目都已依据报告安全裁决时，才允许执行一次 Apply。

执行前再次核对 `config-lock.json` 和所有输入哈希。然后执行与 Dry-run 相同的命令，只做以下两项变化：

- `--output` 改为 `working/03-strict-apply` 的绝对路径；
- `--refinement-mode` 改为 `apply`。

其他输入、模板、Provider、严格选项、字段更新、渲染选项和派生配置必须完全一致。不得在 Dry-run 与 Apply 之间调整提示、模型、阈值、组件、锚点或配置。

Apply 完成后：

1. 保存退出码、标准输出、标准错误和耗时。
2. 在 Apply 输出根中要求 `run_result.json` 唯一。
3. 按退出码和报告状态决定最终状态，不凭 `styled.docx` 是否存在单独判断成功。
4. 退出码 `1`、`4` 或关键报告缺失时直接进入总结；不得重跑。
5. 退出码 `3` 时仍要复核全部项目；无法安全裁决的项目保持 `review_required`。

## 第 7 阶段：Apply 结果与人工视觉校验

如果 Apply 产生可检查结果，读取本次运行实际生成的全部相关报告，至少覆盖：

- 运行结果和发布状态；
- 包完整性和内容完整性；
- 质量门禁；
- 样式绑定；
- refinement 计划、验证和执行结果；
- 字段更新及字段错误；
- 布局、渲染和视觉回归；
- review items 和 HTML 复核报告。

### 机器证据检查

1. `--render-pdf` 和 `--require-fresh-fields` 已明确请求。Apply 没有实际 PDF、字段结果不新鲜、Word COM 未执行或发生无声降级时，即使总状态显示通过，也记录为边界失败。
2. 比较 Dry-run 与 Apply 中可用的请求哈希、计划摘要、操作序列、角色序列和配置哈希。
3. 除 Apply 必然产生的执行状态外，若语义决策或 refinement 计划发生无法解释的漂移，记录失败或未解决复核项，不重跑。
4. 再次核对三个输入、模板和派生配置的 SHA-256。

### 只读视觉检查

只允许查看程序生成的 PDF或页面图片，不得打开 DOCX 后保存。逐页检查并在 `working/review/apply-visual-review.md` 中记录页码和证据：

1. 封面是第一页，内容完整，无主体正文提前出现。
2. 额外修订页位于封面之后、原正文之前，表格和段落没有被截断。
3. 原正文从正确位置开始，没有丢失首段、重复内容或组件顺序错误。
4. 封面、修订页、目录和正文之间的分页、分节及空白页符合报告中的计划。
5. 前置页和正文页码格式、起始值、页眉页脚、首页差异、奇偶页差异正确且无串节。
6. 目录层级、点引导符、页码和超链接字段可用。
7. 题目、多级标题和正文保持公司模板的宏观样式，没有被微观处理覆盖。
8. 表格无越界、断裂、错误跨页或重复加粗；表头、边框、内边距和对齐稳定。
9. 图片没有超出版心、拉伸、低清异常、段落固定高度遮挡或被裁切；图片与题注关系正确。
10. 图、表、公式题注及正文中的交叉引用没有错号、断链、重复书签或错误字段文本。
11. 列表与标题没有混淆，附录、脚注尾注和参考文献结构未被破坏。
12. 公式、代码、单位和技术符号没有乱码、字体破坏、空白折叠或内容变化。
13. 全文没有明显截断、重叠、异常大空白、孤行、对象丢失或不可解释的新增内容。

如果 PDF 无法生成，则视觉检查记为“无法执行，原因：强制 PDF 缺失”，总体结果不得判为通过。

### 最终 DOCX 发布副本

1. 只有 Apply 输出中存在唯一、由该运行发布的 `styled.docx` 时，才可复制到 `working/final/`。
2. 使用复制而非移动；不得打开、重新保存、更新字段或修改这个 DOCX。
3. 复制前后计算 SHA-256，只有完全一致才保留发布副本。
4. 如哈希不一致，删除不可信复制件、记录失败；不要重新编译。

## 第 8 阶段：总结、冻结与一次性备份

无论在哪个阶段终止，都必须执行本阶段。先完成 `working/`，最后一次性备份；备份后禁止再修改 `working/`。

### 执行总结

创建 `working/execution-summary.md`，包括：

- 运行 ID、时间、仓库绝对路径；
- 最终状态：`passed`、`review_required`、`blocked` 或 `failed`；
- 终止阶段和直接原因；
- 每个实际执行命令的脱敏形式、退出码和日志路径；
- 输入、模板、派生配置、最终 DOCX、PDF 的绝对路径和 SHA-256；
- 最终 DOCX/PDF 是否存在，字段结果是否新鲜；
- 全部未解决复核项及证据路径；
- 是否发现 Dry-run/Apply 决策漂移；
- 是否确认输入、模板、派生配置和最终 DOCX未被修改；
- 明确写出：`排版阶段已经结束；当前状态审计将在排版快照冻结后，依据 full-test/CURRENT_STATE_FULL_AUDIT_PLAN.md 独立执行。`

如果某产物不存在，明确写“未生成”，不要留空，也不要从别的运行复制替代。

### 一次性备份

1. 确认所有日志、配置、复核记录、最终副本和 `execution-summary.md` 已写完，然后冻结 `working/`。
2. 将完整 `working/` 复制一次到 `backup/snapshot/`。不得增量覆盖旧快照；目标必须预先为空。
3. 对 `backup/snapshot/` 中每个文件按相对路径稳定排序，计算 SHA-256，写入 `backup/SHA256SUMS.txt`。
4. 将 `working/` 与 `backup/snapshot/` 按相对路径比较：文件数量、相对路径、大小和 SHA-256 必须完全一致。
5. 把验证时间、两侧文件数、总字节数和一致性结论写入 `backup/backup-verification.md`。备份清单和验证文件属于备份元数据，不递归备份自身。
6. 备份验证失败时总体状态至少为 `failed`，但不得覆盖或重新生成原始运行结果。

## 第 9 阶段：执行独立的当前状态审计计划

第 1—8 阶段无论以 `passed`、`review_required`、`blocked` 还是 `failed` 结束，在排版 `working/` 已冻结且一次性备份尝试完成后，都继续本阶段。排版失败本身是审计证据，不是跳过审计的理由。

1. 确认 `full-test/CURRENT_STATE_FULL_AUDIT_PLAN.md` 存在，完整读取该文件并计算 SHA-256。文件缺失或不可读时停止审计，不自行编造替代标准。
2. 严格按照该计划执行总体审计、N00—N18 节点审计、横向边界矩阵、证据归档和最终报告。
3. 审计结果只允许写入：

   `full-test/audit-results/current-state-audit-<yyyyMMdd-HHmmss>/`

   不得写回排版运行的 `working/`、`backup/snapshot/`，也不得修改源代码、测试、文档、默认配置或公共示例。
4. 第 1—8 阶段的禁止读代码规则不延伸到本阶段；本阶段可以按审计计划只读检查当前代码、测试、文档和配置，以核对当前事实。但仍禁止查看旧审计来代替验证、修改实现、修复失败或形成发展规划。
5. 把排版备份 `backup/snapshot/`、`SHA256SUMS.txt` 和 `backup-verification.md` 作为只读端到端证据。备份不完整时记录证据缺口，继续完成其他可执行节点。
6. 不得为了审计获得更好结果而重新执行第 4 或第 6 阶段的正式 AI 排版。审计需要的额外夹具和节点测试必须隔离在审计结果目录中，并遵守审计计划的安全边界。
7. 最终必须生成或明确说明为何无法生成：
   - `FINAL_CURRENT_STATE_AUDIT.md`；
   - `AUDIT_COMPLETION_CHECKLIST.md`；
   - 功能—边界矩阵；
   - 文档—代码—测试追踪矩阵；
   - 配置、产物和环境矩阵；
   - findings JSON/CSV；
   - 证据索引和 `SHA256SUMS.txt`。
8. 审计不完整时不得标记为完成；要列出未执行节点、环境阻断和已有证据。审计报告不得包含修复计划、排期或未来功能建议。

## 最终验收和回复格式

结束前执行只读核对：

1. 再次运行 `git status --short`，保存到 `backup/final-git-status.txt`。
2. 相对于任务开始时记录的 Git baseline，不得出现由本次执行新增的、应被 Git 跟踪的文件。
3. 所有排版测试产物必须位于唯一的 `full-test/output/full-formatting-boundary-<时间戳>/` 下，所有审计产物必须位于唯一的 `full-test/audit-results/current-state-audit-<时间戳>/` 下。
4. 三个输入、公司模板、派生配置和最终 DOCX 的哈希检查符合前述规则。
5. 正式 AI Dry-run 和 Apply 各执行不超过一次，且没有严格度降级。
6. 每个实际产生的人工复核项都有书面裁决或明确的未解决状态。
7. `working/` 已完成一次且仅一次的完整快照备份并通过哈希验证。
8. 已按 `CURRENT_STATE_FULL_AUDIT_PLAN.md` 完成审计，或明确标记审计不完整并列出全部未验证节点。

最终向用户简洁报告：

- 排版最终状态、终止阶段，以及审计完成状态；
- 最终 DOCX、PDF、执行总结和备份清单的绝对路径；
- `FINAL_CURRENT_STATE_AUDIT.md`、完成检查表和审计 SHA-256 清单的绝对路径；
- 是否存在未解决复核项；
- 备份验证是否通过；
- 若被阻断，明确说明没有降低严格度或人工修改结果；
- 审计未完成时，列出环境阻断和未验证节点，不得把部分结果表述为完整审计。

不要把 API Key 或其他秘密放入最终回复。
