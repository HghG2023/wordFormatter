# 第二次严格 Test & Audit：预测试结论、临时补丁与正式修复计划

> 状态：仅完成预测试、隔离诊断和修复设计；未修改仓库 `src/`，未执行正式第二次 Test & Audit。本文件用于决定是否批准后续产品代码修改。
>
> 预测试运行：`full-test/output/pretest-second-full-formatting-20260811-073103/`

## 1. 本次决策结论

当前程序尚不适合直接启动正式第二次 Test & Audit。

预测试已经贯通以下链路：三个输入/模板准备、严格 AI + rules 识别、Dry-run 计划、宏观与微观 Apply、Word COM 字段刷新、重新分页、PDF 导出和 67 页逐页视觉检查。关闭 DeepSeek 思考模式后，AI 阶段约 `217.2s`；完整 Apply、Word 字段刷新和 PDF 导出约 `97.4s`。因此将每个正式阶段的进程上限设为 `500s` 足够，原 `300s` 超时不是 API、密钥、模型或网络不可用导致。

但是，当前基线与诊断运行仍发现多个真实阻点：

1. 正式基线的 `--style-conflict-policy block` 会把公司模板的预期样式接管当成冲突并退出 `4`；公开文档定义的安全策略是 `replace-template-owned`。
2. 当前 Provider 未显式关闭 DeepSeek thinking，默认思考增加延迟；关闭后 7 个批次在 500 秒内完成。
3. 双语题注的数据模型、跨引用候选去重、原生字段扫描、OMML 与正文坐标映射等问题会依次阻断计划或编译。
4. 临时修复后 `1266/1266` 个操作执行成功，Word COM 也返回 `fresh`，但 Word 保存后的正常 OOXML 规范化被完整性检查误报为业务内容破坏。
5. 权威 Word PDF 的真实视觉结果仍不合格：目录未插入；章编号题注普遍显示 `0-x`；前置页和正文页码/分节没有按配置收敛；部分特殊段落整段粗体过重。

因此不能把临时 overlay 的结果称为 `assisted_passed`，也不能通过放宽质量门禁发布结果。建议先批准并实现本计划第 7 节的修复，再启动正式 Prompt。

## 2. 严格范围与不变项

预测试遵守以下边界：

- 原始三个 DOCX、公司模板、公共 refinement 配置保持只读；
- 仓库 `src/` 未因本次预测试修改；
- 所有试验性代码仅位于被 Git 忽略的 `full-test/output/.../working/intervention/INT-PRE-*/runtime/src/`；
- 临时代码用于定位缺陷和证明修复方向，不满足正式 Prompt 的“每次介入 2 文件/20 行”政策，不得复制为正式 assisted 结果；
- 没有手工制造或修改程序的 `decision_response.json`、计划、质量状态、最终 DOCX 或 PDF；
- `field-finalizer-input.docx/pdf` 是从被程序编译出的失败快照复制后，由相同 Word COM finalizer 在隔离副本上生成的诊断证据，不是程序发布产物；
- 本轮没有执行正式审计报告，只进行了正式运行前所需的预测试视觉检查。

## 3. 时间、AI 模式与运行预算

### 3.1 正式固定时间

正式 Prompt 应固定：

- Strict Dry-run 进程总上限：`500s`；
- Strict Apply 进程总上限：`500s`；
- Word COM 单独后端上限仍建议 `180s`，不得占用无限时间；
- 每个阶段超时后只记录 `124`，不得降低严格度或重复碰运气；
- 500 秒是正式基线参数，不再作为“局部介入后才允许增加”的调整。

预测试实测预算：

| 阶段 | 耗时 | 结论 |
| --- | ---: | --- |
| 原正式 baseline | `300s` 后退出 `124` | 外层执行器主动终止，不是程序主动退出 |
| AI + rules，thinking disabled | `217.2s` | 500 秒内完成；含 2 个模板批次、5 个正文批次及两次批次级重试 |
| 严格 Dry-run（复用真实 AI 决策） | `15.4s` | 退出 `3`，只有复核项，无阻断项 |
| Apply + 1266 operations | 约 `40.8s` DOCX 编译 | 所有操作成功 |
| Word COM 字段刷新/PDF | `32.7–37.2s` | Word 16.0，fresh，PDF 成功 |
| 完整诊断 Apply | `97.4s` | 到达质量聚合并因完整性检查退出 `4` |

### 3.2 强制关闭思考模式

正式运行必须在公开配置或 CLI 中提供明确的 Provider 契约，例如 `thinking_mode: disabled`；OpenAI-compatible Chat Completions 请求应等价发送：

```json
{"thinking": {"type": "disabled"}}
```

要求：

- 关闭 thinking 是正式配置，不是测试期临时修补；
- 请求日志只记录 `thinking_mode: disabled`，不记录请求正文、API Key 或 Authorization；
- 若 Provider 不接受该参数，程序必须返回可定位的兼容错误，不得静默重新开启 thinking；
- 正式预检必须从脱敏的请求元数据证明 thinking 已关闭；不能证明则停止，不启动正式 AI 排版；
- 不修改模型、温度、语义 Prompt、决策 schema 或 AI 返回文本。

## 4. 预测试执行事实

### 4.1 AI 和 Dry-run

关闭 thinking 后，DeepSeek 请求认证、模型和非空响应均正常。批次耗时：

| 批次 | 块/请求规模 | 耗时 |
| --- | --- | ---: |
| template-1 | 100 blocks / 361410 bytes | `33.8s` |
| template-2 | 16 blocks / 62426 bytes | `5.2s` |
| document-1 | 100 blocks / 463814 bytes | `34.2s` |
| document-2 | 100 blocks / 328619 bytes | `22.3s` |
| document-3 | 100 blocks / 339796 bytes | `24.7s` |
| document-4 | 含一次重试 | `45.5s` |
| document-5 | 含一次重试 | `39.5s` |

修复结构阻点后，Dry-run 达到 `review_required/3`，无 blocking issue。最终 Apply 所用计划包含 `314` 个 refinement intents、`142` 个 refinement review items，并保留识别阶段复核项。

### 4.2 Apply 与字段

使用安全的模板所有权策略 `replace-template-owned` 后：

- Render operation：`1266` 成功、`0` 失败、`0` review operation；
- 样式角色：要求 `15`、绑定 `15`；
- 样式导入：新增 `10`、替换模板所有 `12`、复用 `3`；
- 字段更新：`word_com`、Word `16.0`、`fresh`；
- 字段校验：`passed`；
- PDF：成功生成，`67` 页；
- 布局校验：只有 1 张图片有效 DPI `146.83` 低于配置 `150`，为非阻断复核；
- 视觉回归程序报告：`passed`，但它只验证 PDF 可读、页数和低分辨率缩略图生成，不能替代人眼审计。

### 4.3 67 页预测试视觉结论

逐页检查 `working/04-visual-probe/contact-sheets/` 及原始页面 PNG 后：

| 项目 | 结果 | 证据/影响 |
| --- | --- | --- |
| 封面顺序 | 通过 | 第 1 页为封面 |
| 修订页顺序 | 通过 | 第 2–3 页为声明/任务与修订内容，正文随后开始 |
| 正文内容、图片、公式 | 未见整体丢失或大范围遮挡 | 67 页均已目视；未发现图片被固定段落高度直接裁切 |
| 目录 | 失败 | `toc_anchor_not_unique`，未插入目录；正文直接开始 |
| 图表题注章号 | 严重失败 | 大量中英文题注为 `图 0-1`、`Figure 0-1`、`Table 0-x` |
| 标题编号与题注联动 | 失败 | Heading 文本看似 `1/1.1/...`，但 OOXML `numId=0`；`STYLEREF 1 \\s` 返回 `0` |
| 分节和页码 | 失败 | 封面出现阿拉伯页码；前置页未使用预期罗马页码；正文未可靠从 1 重启；奇偶页脚显示不连续 |
| 页眉 | 部分通过 | 奇偶页呈现不同页眉，但与 section/page-number 契约未形成完整闭环 |
| 表格 | 基本可读 | 未见越出版心；仍须在正式 Audit 中逐表校验边框、宽度、跨页和重复表头 |
| 图片 | 基本可读 | 比例和版心总体稳定；存在 1 张低 DPI 复核项，大量图页留白需按计划逐对象审计 |
| 公式/单位/符号 | 基本可读 | 未见明显乱码或 OMML 破坏；正式 Audit 仍需逐对象文件层校验 |
| 特殊段落 | 需复核 | 一组总结/结论段整段粗体，视觉权重过高；应核对 `paragraph.conclusion` 配置和语义识别 |
| 内容重叠/截断 | 未见明显问题 | 不等于发布通过；目录、题注和分节已足以阻断 |

## 5. 一次性临时 overlay 的作用与合法性

预测试建立 `INT-PRE-001`—`INT-PRE-014` 的累积隔离副本。它们是诊断工具，不是正式 Prompt 允许的兼容介入。

| 临时项 | 证明的原因/方向 | 是否可作为正式介入 |
| --- | --- | --- |
| INT-PRE-001 | Provider 显式关闭 thinking，并记录批次/重试耗时 | 否；应转为正式 Provider 配置和日志能力 |
| INT-PRE-002 | 空 review 输出路径被 `Path("")` 解释成当前目录，异常又掩盖原 Provider 错误 | 否；产品 Bug |
| INT-PRE-003 | 一个图/表可绑定多个双语题注，单一 `caption_node_id` 被后一个覆盖 | 否；数据模型 Bug |
| INT-PRE-004 | 复杂字段的 `separate` 在 OOXML 中可选；116 个合法 TC/SEQ/MACROBUTTON 被误报损坏 | 否；字段扫描 Bug |
| INT-PRE-005 | `preserve_object` 在模板/分节先行变更后仍校验全对象 fingerprint，误阻断纯保留操作 | 否；执行计划 Bug |
| INT-PRE-006 | 双语题注对同一对象重复创建 SEQ/书签，跨引用候选也重复 | 否；题注/交叉引用 Bug |
| INT-PRE-007—011 | 多个文本扫描器把 OMML `m:t` 当成正文 `w:t`，导致 span 坐标累计漂移 | 否；统一文本坐标契约 Bug |
| INT-PRE-009 | 报告聚合对 `actual_effects: null` 崩溃，且异常日志缺 traceback | 否；可观测性/健壮性 Bug |
| INT-PRE-012 | 完整性逻辑把微排版 span 当文本改写，并漏配模板 header rel 名称 | 否；质量门禁 Bug |
| INT-PRE-013 | 字段后端无 PDF 时仍把 `None` 传给 PDF 比较器 | 否；错误传播 Bug |
| INT-PRE-014 | 验证 Word 会移动组件书签到段落/表格内部并重写关系 ID/媒体目标名 | 否；仅为尚未完成的完整性修复原型 |

正式执行不得直接使用这些 overlay，也不得把其累积输出标成 `assisted_passed`。批准代码修复后，应在仓库源码中按独立测试驱动修改重新实现，并删除对临时 runtime 的依赖。

## 6. 已确认根因

### R-01 原 `124` 超时

- 外层命令在 `300s` 主动终止；程序没有返回业务退出码；
- AI 按模板 2 批 + 正文 5 批串行调用；
- DeepSeek V4 默认 thinking 增加响应时间；
- 关闭 thinking 后 AI 全阶段 `217.2s`，证明 API/Key/model/network 可用；
- 修复：正式总上限 `500s` + Provider 显式 thinking disabled + 批次关键日志。

### R-02 模板冲突策略与公司模板用途矛盾

- `block` 会阻断同名不同 ID、同 ID 不同定义以及 numbering 变更；
- 公司模板作为样式权威时，这些变更中的一部分正是预期模板接管；
- `replace-template-owned` 只替换模板包明确拥有的样式，仍阻断非模板所有的冲突；
- 修复：正式 Test 固定使用 `replace-template-owned`，同时保持 `strict`、精确样式绑定、`safe` 直接格式和全部质量门禁。

### R-03 双语题注是一对多绑定

- 输入中 44 个图/表对象各有中英文题注；
- 原树只保存一个 `caption_node_id`，第二个题注覆盖第一个；
- 正确模型需要 `caption_node_ids[]`，同时保留兼容主题注；
- 同一对象只能有一个编号所有者；其他语言题注应 REF 同一书签，而不是再次 SEQ。

### R-04 复杂字段合法性判断过严

- 输入共 173 个复杂字段；116 个没有 `separate`，包括 TC 44、SEQ 40、MathType MACROBUTTON 32；
- 它们具有 begin/end/instruction，不能只因缺少可选 separator 判损坏；
- 修复后仍须严格阻断缺 instruction、缺 end、非法嵌套和结构破损。

### R-05 正文 span 坐标没有统一命名空间

- Raw 文本和 Word 正文坐标只应由 WordprocessingML `w:t/w:tab/w:br` 组成；
- 原实现的多个扫描器按 local-name 匹配，把 OMML `m:t` 重复计入正文；
- 在含 L1/L2/L3 公式的段落中出现 `+2/+4/+6` 累计偏移，最终改错文本或触发 precondition；
- 修复应采用一个共享的 WML 坐标映射器，而不是在 5 个文件分别复制过滤规则。

### R-06 Word 后处理与完整性检查语义不一致

- Word 会将 body 级组件书签规范化到表格单元格/段落内部；
- Word 会重排 relationship ID、重新分配 media 目标名、刷新字段结果和 TOC；
- 当前检查按书签直接父节点、relationship ID/目标文件名和刷新后的可见字段结果比较，产生大量假阳性；
- 修复必须分成“编译后、Word 前完整性”与“Word 后字段感知完整性”，不能简单跳过 Word 后检查。

### R-07 章编号题注输出 `0-x`

- Heading 视觉文本包含手工编号，但 OOXML `numId=0`，不是可供 STYLEREF 读取的真实多级列表编号；
- 题注计划仍生成 `STYLEREF 1 \\s`，Word 正确返回 `0`；
- 当前字段校验只检查字段结构/新鲜度，没有检查结果语义为 0；
- 修复应建立跨插件前置条件：章编号题注只有在 Heading 对应级别已绑定真实可更新编号时才能执行，否则严格阻断或按显式配置使用全局编号，绝不能生成 `0-x`。

### R-08 TOC、分节与页码没有统一锚点计划

- TOC 因 `toc_anchor_not_unique` 被保守跳过；
- 前置组件插入成功，但 section/page-number/header-footer 计划没有在封面、修订页、目录、正文首锚点形成确定边界；
- 视觉上封面出现阿拉伯页码、前置页未用罗马页码、正文未可靠重启；
- 修复需要一个确定的 front-matter/TOC/body 锚点合同及依赖顺序，并把实际 section 数、页码格式/起始值和 header/footer link 状态纳入字段/布局门禁。

## 7. 建议批准的源码修复包

### P0：正式运行可靠性与可观测性（必须）

#### P0-1 Provider thinking 配置

涉及：

- `src/document_engine/recognition/providers/openai_compatible_provider.py`
- CLI/provider 配置合同、README 和示例

实现要求：

- 增加 schema 校验的 `thinking_mode: enabled|disabled|provider_default`，本测试固定 `disabled`；
- Chat Completions 只发送 Provider 支持的等价参数；
- 参数不兼容时报告请求阶段、HTTP 状态和错误类型，不回显秘密；
- 不改变 Prompt、温度、模型或返回内容。

#### P0-2 CLI 异常保真

涉及：`src/document_engine/cli/main.py`

实现要求：

- 空 review path 规范化为 `None`，只有真实文件才复制；
- 错误处理不得用二次 `copy2('.')` 掩盖原异常；
- JSON 模式 stdout 只输出机器结果，关键诊断写 stderr/JSONL；
- Windows stdout/stderr 固定 UTF-8，中文路径不得乱码。

#### P0-3 500 秒与心跳日志

正式 runner 规定：

- Dry-run/Apply 各 `500s`；
- 每 `15s` 至少一个阶段心跳，包含阶段名、已完成/总批次、阶段耗时和剩余总预算；
- 超时写 `timeout_stage`、最后成功事件、子进程状态和产物快照；
- 不在超时后自动重试。

### P1：计划与编译正确性（必须）

#### P1-1 一对多题注树合同

涉及：

- `src/document_engine/tree/builder.py`
- `src/document_engine/tree/validator.py`
- 相关 contracts/schema/serializer/tests

验收：44 个双语对象均可双向互认；旧单题注输入兼容；错误交叉绑定仍严格阻断。

#### P1-2 双语编号所有权与跨引用去重

涉及：`src/document_engine/refinement/feature_plugins.py` 及题注/交叉引用测试。

验收：每对象恰好一个 SEQ/书签；第二语言题注 REF 同书签；候选按 `object_id` 去重；不存在重复编号递增。

#### P1-3 原生字段扫描

涉及：`src/document_engine/refinement/native_inventory/scanner.py`。

验收：无 separator 的合法 TC/SEQ/MACROBUTTON 通过；缺 instruction/end 或非法嵌套继续退出 `4`。

#### P1-4 统一 WML 正文坐标映射器

涉及当前重复扫描点：

- `renderer/source_locator.py`
- `renderer/ooxml_operations/field_ops.py`
- `renderer/ooxml_operations/run_span_ops.py`
- `refinement/micro_typography/segmentation/run_span_mapper.py`
- `refinement/micro_typography/analyzer.py`

实现要求：提取共享模块，明确排除 OMML `m:t`；对 Unicode、tab、break、field result、表格单元格和嵌套 run 建立统一测试向量。

#### P1-5 preserve 与写操作前置条件分离

涉及：`src/document_engine/renderer/operation_executor.py`。

验收：纯 `preserve_object` 在已计划的模板/section 先行变化后仍可解析；任何写操作仍必须通过 fingerprint/source reference 校验。

#### P1-6 报告副作用安全

涉及：`src/document_engine/workflow/compile.py`。

验收：`actual_effects: null` 不崩溃；异常报告包含脱敏 traceback；生成报告失败不得掩盖最初 operation 错误。

### P2：字段、完整性和真实视觉门禁（必须）

#### P2-1 无 PDF 的确定性失败传播

涉及：`src/document_engine/workflow/compile.py`、visual report tests。

验收：字段后端失败时仍写 field/layout/visual/quality/run_result；visual 标记“请求但不可用”；质量因 `field_update_failed` 阻断；不得出现 `Path(None)`。

#### P2-2 两阶段完整性

涉及：`src/document_engine/quality/refinement_integrity.py` 和 workflow。

实现要求：

1. 编译后、Word 前：严格验证计划 change budget、业务文本、媒体和关系；
2. Word 后：忽略字段 result 的预期刷新和 relationship ID/媒体文件名重排，但按关系类型、目标内容哈希、源 part 和对象引用验证语义不变；
3. 组件书签范围必须兼容 Word 将 bookmark 移入 table/p 的规范化；边界段落只排除书签前的组件内容，不得吞掉正文首段；
4. pre/post 报告分开保存，任何真实业务文本、媒体内容或对象引用丢失仍阻断。

#### P2-3 章编号题注的跨插件门禁

涉及：heading numbering、caption planner、field validation。

验收：

- chapter mode 先证明 Heading 1 为真实自动编号；
- 手工编号未安全迁移时，Apply 严格阻断并给出 source IDs；
- 字段刷新后拒绝 `0-x`、空结果、`Error!`；
- 第 1/2/3/4 章首个图表分别显示 `1-1/2-1/3-1/4-1`，双语题注共享编号。

#### P2-4 TOC/section/page-number/header-footer 统一计划

验收：

- 使用 T1 确定正文首锚点，不允许 `auto` 在本固定输入上继续模糊；
- 固定顺序为封面 → 修订页 → 目录 → 正文；
- 封面无正文阿拉伯页码；前置页按配置用罗马页；正文从 1 重启；
- 各 section 的 `pgNumType`、`titlePg`、`evenAndOddHeaders`、header/footer relationship 和 link-to-previous 均有计划与报告；
- TOC 实际存在、字段新鲜、1—6 级样式和点引导符/页码可视；
- 缺唯一锚点时在 Dry-run 阻断，不得到 Apply 后仅产生 review 并跳过目录。

#### P2-5 图片段落高度保护

虽然 67 页未见明显遮挡，仍需把原用户关注点纳入回归：

- 图片所在段落若为 exact 行高，计划必须改为 auto/atLeast 或证明图片不受行框裁切；
- 保持图片比例、最大版心宽度和原 media bytes；
- Word PDF 中每张图有可见边界、无裁切，题注不与图片分离；
- 在测试夹具中加入“图片被 exact 行高遮挡”的专用 DOCX。

### P3：配置修正（不涉及降低严格度）

1. 正式样式策略固定 `replace-template-owned`；仍保持 strict、safe、精确绑定和未计划变化阻断。
2. 明确 `paragraph.conclusion` 是否允许整段粗体。推荐默认仅标题/标签粗体，普通结论正文不整段粗体；若公司规范要求整段粗体，应在配置和视觉验收中明确。
3. `toc.insertion_anchor`、`section.body_start_anchor` 使用同一已确认锚点，不继续使用 `auto`。
4. 所有 18 个 refinement 插件保持 enabled；清理/删除/文本归一化继续关闭。

## 8. 必须补充的关键日志

新增统一 JSONL 事件流，每行至少包含：

```text
timestamp, run_id, stage, event, status, duration_ms,
batch_index, batch_total, block_count, request_bytes,
provider, model, api_style, thinking_mode,
intent_id, operation_id, source_ids,
error_type, error_code, retry_index,
artifact_path, artifact_sha256
```

### 8.1 Provider 日志

- base URL 只记录 scheme/host/规范化 path，不记录 query/key；
- 每批记录准备、发送、首字节/完成、解析、schema 校验；
- 记录 thinking disabled 是否实际进入请求；
- 重试记录明确的错误类别、backoff 和累计耗时；
- 不记录完整 prompt/response，另以已有脱敏 hash 关联。

### 8.2 计划与 operation 日志

- 插件注册顺序、enabled/disabled 原因；
- 每插件对象数、intent 数、review/block 数；
- 每个 intent 的依赖和预期 effects；
- 每个 operation 的 source resolution、precondition、执行耗时和 actual effects；
- preserve 与 write operation 使用不同的 precondition 类型；
- 坐标日志标注 `coordinate_space: wordprocessingml-visible-v1`。

### 8.3 Word COM 日志

- availability、Word version、worker PID、打开/字段更新/TOC 更新/repaginate/save/PDF 各阶段；
- story 类型和字段计数，只记计数不记敏感正文；
- 输出 DOCX/PDF 路径、大小、SHA-256、PDF 页数；
- COM HRESULT、异常类型和阶段；
- 进程超时时只清理本 worker 创建的 Word 实例，不杀全局 Word。

### 8.4 完整性日志

- `pre_finalize_integrity` 与 `post_finalize_integrity` 分离；
- 组件书签规范化前后位置；
- relationship 语义 diff（part/type/content hash），把纯 rId/文件名重排列为 diagnostic noise；
- 字段 instruction hash 和 result 变化分类；
- 第一个业务块、表格、媒体或关系不一致的精确 XPath/part，不输出几百项无摘要的大列表。

### 8.5 Runner 日志

- 使用 UTF-8 StandardOutputEncoding/StandardErrorEncoding；
- stdout/stderr 实时落盘并可在运行中读取，避免 `ReadToEndAsync` 到进程退出后才获得 Provider 进度；
- 500 秒超时前 60/30/10 秒发预算事件；
- 退出时记录子进程退出码、是否 timeout kill、最后事件和关键产物存在性。

## 9. 测试实施顺序

1. 为每个根因先添加最小失败单元测试；确认当前源码失败。
2. 实现 P0，验证 thinking disabled、UTF-8、原异常保真和 500 秒 runner。
3. 实现 P1-1—P1-6，运行 tree/field/micro/renderer 全部单元与集成测试。
4. 使用本固定输入执行一次 rules-only strict Dry-run，验证结构和坐标，不调用 AI。
5. 实现 P2-1/P2-2，分别用 Word 前/后 DOCX fixture 验证完整性，不绕过真实损坏。
6. 实现 P2-3/P2-4/P2-5，增加 Word COM Windows 集成测试和小型视觉 fixture。
7. 重新执行公司模板校验；核心角色、动态组件角色和 fallback 覆盖必须 `passed/0`。
8. 使用正式 Prompt 进行一次新的 AI strict Dry-run 和一次 Apply；不得复用本预测试的 AI response 充当正式结果。
9. 冻结、备份后再执行完整 Audit。

## 10. 最低自动化测试矩阵

| 领域 | 必测场景 |
| --- | --- |
| Provider | thinking disabled 参数；Provider 拒绝参数；超时；空响应；重试；秘密脱敏 |
| CLI | 空/目录/文件 review path；中文路径；异常保真；JSON stdout |
| Tree | 单题注、双语题注、三题注、错误互惠、旧 schema 兼容 |
| Native fields | separator 可选；缺 begin/end/instruction；嵌套字段；MathType MACROBUTTON |
| Coordinates | w:t + m:t 混排；多公式累计偏移；表格；field result；tab/break；Unicode |
| Caption | 一个对象一个 SEQ；其他语言 REF；书签唯一；候选去重；章节重启 |
| Preserve | 上游计划变更后 preserve 通过；write fingerprint 不匹配仍阻断 |
| Integrity | Word 移动组件书签；rId 重排；media 重命名；字段结果刷新；真实正文/图片丢失 |
| PDF | Word 不可用、导出失败、PDF 缺失、PDF 生成、visual compare `None` |
| TOC/section | 唯一/模糊锚点；封面/修订/目录/正文边界；罗马/阿拉伯重启；奇偶/首页页眉页脚 |
| Image | exact 行高遮挡；浮动图；低 DPI；超版心；比例保持 |
| End-to-end | 当前公司模板 + 3 个固定输入；strict Dry-run/Apply；500 秒；完整 backup |

## 11. 正式 Test 的通过门槛

正式 Test 允许总体 `review_required/3`，但只有非阻断且逐项有证据的人工复核项。至少满足：

- thinking 明确为 disabled；Dry-run/Apply 各在 `500s` 内结束且不超时；
- 模板校验 `passed/0`，所有实际角色精确绑定；
- 公司模板采用 `replace-template-owned`，不存在非模板所有冲突；
- 所有宏观和 18 个微观插件均有 intent、明确 preserve/review，或证明输入无对象；
- 所有 planned operations 成功，无未计划 operation；
- Word COM `fresh`，实际生成 PDF；
- pre/post finalize 完整性均通过；
- 封面、修订页、目录、正文顺序正确；
- 题注不存在 `0-x`，双语编号一致，REF/书签无重复或断链；
- 前置页和正文页码/页眉页脚按 section 契约落地；
- 图片无 exact 行高遮挡、越界或变形；
- DOCX 仅由程序发布，复制前后 hash 一致；
- working 完整备份并核验后才进入 Audit。

任一关键门槛失败，应保留为正式边界结果并继续可执行 Audit，不得在 Test 内继续修 Bug。

## 12. 正式 Audit 的重点新增项

除原 Prompt 的逐 effect 审计外，必须特别检查：

1. thinking disabled 的配置、请求证据与耗时；
2. 500 秒预算、心跳和超时传播；
3. `replace-template-owned` 只影响模板所有样式，没有扩大替换范围；
4. 双语题注的 SEQ/REF 所有权和视觉号码；
5. Heading 自动编号与 STYLEREF 的真实联动；
6. Word 前/后两阶段完整性报告是否同时通过；
7. Word 规范化书签、关系 ID 和 media 名称没有被误当业务改变；
8. 目录、section、页码、首页/奇偶页眉页脚逐页闭环；
9. 图片段落 exact 行高和每一张图的可见边界；
10. 程序 visual report 与 150–200 DPI 人眼逐页结论的差异。

## 13. 证据位置

主要证据：

- 原正式超时：`full-test/output/second-full-formatting-20260811-004455/working/execution-summary.md`
- 预测试根目录：`full-test/output/pretest-second-full-formatting-20260811-073103/`
- thinking disabled AI 命令/日志：`working/01-dry-run-assisted-INT-PRE-002/`
- 通过计划验证的 Dry-run：`working/01-dry-run-continued-INT-PRE-004/`
- 完整诊断 Apply：`working/02-apply-diagnostic-template-owned-INT-PRE-013/`
- Word COM 独立验证：`working/03-field-finalizer-probe/`
- 67 页 PNG：`working/04-visual-probe/pdf-pages/`
- 12 张全页 contact sheets：`working/04-visual-probe/contact-sheets/`
- 关键发现整页证据：`working/04-visual-probe/evidence/`
- 所有临时源副本：`working/intervention/INT-PRE-*/runtime/src/`

## 14. 需要用户批准的决策

建议一次性批准 `P0 + P1 + P2 + P3`，按第 9 节顺序实现并逐项测试，然后再执行正式第二次 Test & Audit。

可选决策：

| 选择 | 后果 |
| --- | --- |
| 批准全部 P0—P3（推荐） | 有条件达到真实 Word 全流程；仍以正式 Test/Audit 结果为准 |
| 只批准 P0/P1 | AI 和编译更稳定，但题注、目录、分节和 Word 后完整性仍会阻断，不适合宣称全效果验证 |
| 不修改代码 | 可立即执行正式 Prompt，但预计保留 `124/4`、无目录、`0-x` 题注和分节失败等当前边界结果 |

批准不等于允许把预测试 overlay 直接合并。正式修改必须重新实现、审查、测试，并保持每个根因的失败测试和修复证据。
