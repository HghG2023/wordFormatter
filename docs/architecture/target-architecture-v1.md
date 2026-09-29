# WordFormatter 目标架构 v1

## 1. 架构目标

WordFormatter v1 是面向中文或双语企业技术报告的 **DOCX 高保真原位排版内核**。它必须同时满足：

- **集成易用**：Windows 本机 Web 一键运行，CLI 和 Python SDK 使用同一内核。
- **功能解耦**：可只改标题、只改表格或只改指定类别；未选择能力不能写入。
- **内容保真**：默认不清洗标点、空白或正文；业务内容、媒体和保护对象语义不可改变。
- **模型可替换**：LLM 只做分类、关系判断和消歧，不生成 OOXML、不改写正文。
- **可证明交付**：文件生成不代表成功，只有质量门全部通过才可发布。
- **可演进训练**：先使用成熟模型，后续在授权、脱敏和金标评测基础上逐步替换为自研分类模型。

## 2. 非目标

- v1 不支持 PDF/OCR 输入。
- v1 不提供 Rebuild Renderer，不从抽象树重建整份 DOCX。
- v1 不让生成式模型直接输出 OOXML、样式 XML 或正文补丁。
- v1 不把 Web 或 CLI 变成第二套业务引擎，也不交付 Agent Skill。
- v1 不以测试覆盖率代替业务准确率、视觉一致性或保护对象完整性。

## 3. 核心原则

1. **事实与决策分离**：输入事实不可变，模型输出是带证据、可弃权的决策。
2. **计划与执行分离**：所有写入先形成可审计计划，再由确定性执行器落地。
3. **最小写权限**：权限绑定到 capability、目标对象和属性，不绑定到“插件代码可信”。
4. **默认拒绝**：未知对象、未知域、未声明写入和未接受质量问题一律不发布。
5. **单向依赖**：内核不知道 Web、CLI、云模型 SDK 或 Word COM。
6. **相同输入可回放**：输入、配置、模型请求/响应和操作计划均以版本和哈希固定。
7. **工作区与交付区分离**：`review_required` 可留工作区，不得进入最终交付目录。

## 4. 七层架构

```text
L7  Local Web / CLI / Python adapters
                    |
L6  Application services and job orchestration
                    |
L5  Verification, release state machine, delivery
                    |
L4  Deterministic operation executor and finalizers
                    |
L3  Capability packages and planning
                    |
L2  Semantic decision plane and provider routing
                    |
L1  Immutable document-fact kernel

依赖只允许从高层指向低层；同层通过公开契约交互。
```

### 4.1 L1：不可变文档事实内核

职责：

- 安全读取 DOCX ZIP 与 OOXML 部件。
- 构建稳定 source ID、body order、段落/表格/图片/节/域/关系索引。
- 建立修订、批注、SDT、OLE、外部关系、脚注尾注、公式、宏和签名的 canonical snapshot。
- 提供只读 query/index，不提供写方法。
- 计算输入事实哈希、 authored-content 哈希、媒体哈希和保护语义哈希。

输出是 `DocumentFacts v1`。它在一次 Job 内不可变，并可由多个 Capability 共享，避免重复全量扫描。

### 4.2 L2：语义决策平面

职责：

- 从事实内核选择最小必要特征，不传递完整 OOXML。
- 调用规则、文件回放、DeepSeek 或其他经批准的 Provider。
- 校验请求覆盖率、source hash、响应 Schema、模型身份、置信度和弃权。
- 产生 `SemanticDecisionEnvelope v2`。

本层没有 OOXML 写入依赖。Provider 不得接收输出路径、操作执行器或 document handle。

### 4.3 L3：Capability 平面

职责：

- 发现、描述和选择版本化 Capability。
- 依据 manifest 获取 read slice 和 required semantic decisions。
- 产生带 provenance、precondition、change budget 和 rollback group 的操作计划。
- 在执行前进行依赖、冲突、风险和写范围静态验证。

每项能力是独立包，而不是集中式 if/else 或一个巨型插件文件。

### 4.4 L4：确定性操作执行器

职责：

- 只执行 operation registry 中已注册、已授权的操作。
- 在隔离工作副本上使用 in-place OOXML transaction。
- 校验目标、前置哈希、变更预算和执行顺序。
- 记录每个实际修改的 pre/post hash、耗时和 rollback group。
- 调用受策略约束的 finalizer；Word COM 作为外部执行后端，不属于内核。

执行器不重新解释语义，不补全模型结果，也不根据自然语言生成操作。

### 4.5 L5：验证与发布

职责：

- 按 capability 运行专属验证器和全局安全门。
- 验证 authored content、exact visible content、媒体、关系、保护语义和实际写范围。
- 在目标 Word 版本上做 allowlist 域更新、分页和逐页像素/布局检查。
- 产生 `RunResult v3`、审计证据包和唯一发布资格。
- 只有 `deliverable=true` 时才原子复制/移动到交付目录。

### 4.6 L6：应用服务

公开唯一用例入口：

```python
class FormattingService:
    def plan(self, spec: JobSpecV1) -> PlanResultV1: ...
    def run(self, spec: JobSpecV1) -> RunResultV3: ...
    def verify(self, spec: JobSpecV1, artifact: ArtifactRef) -> RunResultV3: ...
    def release(self, job_id: str, approval: ReleaseApprovalV1) -> RunResultV3: ...
```

职责还包括 Job 生命周期、取消、checkpoint、幂等、缓存、provider routing、工作区租约和批处理并发控制。

### 4.7 L7：本机 Web/CLI/Python 适配器

- 本机 Web：FastAPI + Jinja2 + HTMX，通过单独 worker process 调用应用服务。
- CLI：只解析参数、提交 JobSpec、呈现进度和映射退出码。
- Python SDK：导出版本化 contract 和 `FormattingService`。

## 5. Capability 包

### 5.1 推荐目录

```text
src/document_engine/
  kernel/
    facts/
    inventory/
    canonicalization/
    protection/
  semantics/
    contracts/
    providers/
    routing/
    evaluation/
  capabilities/
    heading_style/
      manifest.yaml
      schema.json
      analyzer.py
      planner.py
      validators.py
      fixtures/
    table_style/
    caption_binding/
    numbering/
    ...
  operations/
    contracts.py
    registry.py
    executor.py
    ooxml/
  verification/
    gates/
    visual/
    release.py
  application/
    service.py
    jobs.py
    checkpoint.py
  webapp/
    templates/
    static/
    worker.py
  adapters/
    cli/
```

manifest 和 Schema 是运行时契约，Python 模块是实现。Capability 包之间不得直接 import 实现；只通过事实、决策和操作契约交互。

### 5.2 `CapabilityManifest v1`

```yaml
schema_version: capability-manifest/v1
id: wordformatter.heading-style
version: 1.0.0
title: Heading style
config_schema: schema.json

reads:
  facts:
    - paragraph.text_hash
    - paragraph.style_ref
    - paragraph.outline_level
    - section.boundaries
  ooxml:
    - /word/document.xml:pPr
    - /word/styles.xml

writes:
  - part: /word/document.xml
    objects: [paragraph]
    selectors: [selected_heading_source_ids]
    properties:
      - pPr.pStyle
      - pPr.keepNext
      - pPr.keepLines
  - part: /word/styles.xml
    objects: [style]
    selectors: [required_style_dependency_closure]
    properties: [add-if-missing]

dependencies:
  read:
    - wordformatter.structure-recognition@^1
  write: []
conflicts:
  - wordformatter.rebuild-renderer
risk: medium
required_semantics:
  - block_role
  - heading_level
allowed_operations:
  - set_paragraph_style
  - set_keep_constraints
  - import_style_dependency_closure
validators:
  - heading-target-set
  - ooxml-write-scope
  - authored-content-invariant
  - exact-visible-invariant
```

必填字段：

| 字段 | 语义 |
|---|---|
| `schema_version` | manifest 本身的兼容版本 |
| `id` / `version` | 稳定能力 ID 与 SemVer 实现版本 |
| `config_schema` | 独立 JSON Schema；禁止依赖全局巨型 config |
| `reads` | 允许读取的事实和 OOXML 范围 |
| `writes` | part/object/selector/property 级写权限 |
| `dependencies.read` | 可只读依赖；不会自动启用其写操作 |
| `dependencies.write` | 必须由 JobSpec 显式选择，否则违规 |
| `conflicts` | 静态不兼容能力或模式 |
| `risk` | 决定 required gates 与是否允许自动交付 |
| `required_semantics` | 需要的语义标签/关系 |
| `allowed_operations` | 可生成的 operation kind 白名单 |
| `validators` | 专属和全局验证器 ID |

### 5.3 选择与依赖语义

默认 `scope_policy=strict-selected`：

1. JobSpec 只选择 A 时，A 的 read dependency B 可以运行分析，但 B 不能生成写操作。
2. A 如果需要 B 的写操作，B 必须在 JobSpec 中显式选择。
3. 未显式选择时，plan 阶段返回 `CAPABILITY_SCOPE_VIOLATION`，不得静默自动启用。
4. Capability 不能扩大自己的 manifest 权限；动态目标必须是 manifest selector 的子集。
5. finalizer 和 verifier 的必要写入也使用系统 capability ID，并受独立权限控制。

## 6. 公共契约

### 6.1 `JobSpec v1`

```json
{
  "schema_version": "job-spec/v1",
  "job_id": "0198...",
  "input": {
    "kind": "docx",
    "uri": "file:///workspace/input.docx",
    "sha256": "..."
  },
  "template": {
    "kind": "docx-bundle",
    "uri": "file:///workspace/template_package",
    "version": "2026.08"
  },
  "capabilities": [
    {
      "id": "wordformatter.heading-style",
      "version": "1.0.0",
      "config": {"levels": [1, 2, 3]}
    }
  ],
  "scope_policy": "strict-selected",
  "mode": "apply",
  "fidelity": {
    "authored_content": "exact",
    "visible_content": "exact",
    "protected_semantics": "exact",
    "representation_changes": []
  },
  "privacy": {
    "classification": "confidential",
    "cloud_allowed": false,
    "retain_content": false
  },
  "model_policy": {
    "route": "local-only",
    "required_model_versions": [],
    "timeout_ms": 60000,
    "max_retries": 1,
    "on_low_confidence": "review",
    "on_unavailable": "block"
  },
  "finalizers": [
    {"id": "word-update-fields", "policy": "allowlisted"},
    {"id": "word-export-pdf", "required": true}
  ],
  "delivery": {
    "workspace_uri": "file:///workspace/jobs/0198...",
    "final_uri": "file:///deliverables/report.docx",
    "on_review_required": "retain-workspace"
  }
}
```

约束：

- 输入哈希必须在预检和执行前各校验一次。
- v1 仅接受 `input.kind=docx`。
- `mode` 为 `plan`、`apply` 或 `verify`。
- 隐私策略不得由 Provider 覆盖。
- delivery 策略不得把 `review_required`、`blocked` 或 `failed` 解释为可交付。

### 6.2 `SemanticDecisionEnvelope v2`

```json
{
  "schema_version": "semantic-decision/v2",
  "request_hash": "...",
  "facts_hash": "...",
  "provider": {
    "kind": "openai-compatible",
    "name": "approved-provider",
    "model": "pinned-model-id",
    "revision": "pinned-revision",
    "prompt_version": "enterprise-report-v3"
  },
  "decisions": [
    {
      "source_id": "p-0042",
      "role": "heading",
      "level": 2,
      "relations": [
        {"type": "parent", "target_source_id": "p-0031", "confidence": 0.99}
      ],
      "confidence": 0.982,
      "calibration": {"method": "temperature-v2", "bucket": "0.98-0.99"},
      "abstained": false,
      "evidence": ["outline-pattern", "font-rank", "context-window"]
    }
  ],
  "coverage": {
    "requested": 120,
    "returned": 120,
    "hash_matches": 120,
    "duplicates": 0
  }
}
```

v2 增加：

- 显式关系边和候选目标。
- `abstained` 与机器可读理由。
- 校准后置信度，而不是仅模型自报概率。
- Provider、模型、revision、prompt/schema 来源。
- 请求覆盖率和 source hash 匹配汇总。

v1 兼容适配：

- 原有 role/level 逐项映射，`relations=[]`。
- 缺失置信度标记为 `uncalibrated`，不得伪造概率。
- 旧响应的原始 canonical bytes/hash 保留在 provenance 中。
- 适配不修改原决策；任何无法表达的字段进入 `extensions.legacy`。

### 6.3 `Operation v2`

```json
{
  "schema_version": "operation/v2",
  "operation_id": "op-000127",
  "capability": {"id": "wordformatter.heading-style", "version": "1.0.0"},
  "kind": "set_paragraph_style",
  "target": {
    "part": "/word/document.xml",
    "source_id": "p-0042",
    "property": "pPr.pStyle"
  },
  "precondition_hash": "...",
  "arguments": {"style_id": "Heading2"},
  "expected_effect": {
    "authored_text_delta": 0,
    "media_delta": 0,
    "protected_semantics_delta": 0
  },
  "change_budget": {
    "max_targets": 1,
    "max_properties": 1,
    "allowed_parts": ["/word/document.xml"]
  },
  "rollback_group": "rg-heading-0042"
}
```

所有操作必须可序列化、可稳定哈希、可 dry-run。执行器拒绝：

- capability 未选择或版本不匹配；
- kind 不在 manifest allowlist；
- target 超出 write set；
- precondition hash 不匹配；
- change budget 预计或实际超限；
- 依赖或冲突未满足。

### 6.4 `RunResult v3`

```json
{
  "schema_version": "run-result/v3",
  "job_id": "0198...",
  "status": "review_required",
  "deliverable": false,
  "workspace_artifact": {"uri": "file:///workspace/jobs/0198.../styled.docx", "sha256": "..."},
  "delivery_artifact": null,
  "capabilities": [
    {
      "id": "wordformatter.heading-style",
      "version": "1.0.0",
      "status": "passed",
      "planned_operations": 42,
      "applied_operations": 42,
      "actual_changes": 42,
      "model_sources": ["approved-provider/pinned-model-id"],
      "gates": ["write-scope", "authored-content", "exact-visible"]
    }
  ],
  "gates": [
    {"id": "protected-semantics", "status": "passed", "severity": "S0"},
    {"id": "visual-layout", "status": "review_required", "severity": "S2"}
  ],
  "review_items": [],
  "checkpoints": [],
  "provenance": {
    "input_hash": "...",
    "job_spec_hash": "...",
    "plan_hash": "...",
    "engine_version": "..."
  },
  "timings_ms": {
    "facts": 0,
    "model": 0,
    "planning": 0,
    "execution": 0,
    "word": 0,
    "visual": 0
  }
}
```

状态语义：

| 状态 | 含义 | 工作区 | 最终交付 |
|---|---|---|---|
| `passed` | 所有 required gate 通过 | 保留或清理 | 允许 |
| `review_required` | 可复核，但存在弃权、未接受 S2 或人工确认项 | 保留 | 禁止 |
| `blocked` | 权限、保护、策略或预检拒绝 | 保留证据，不一定有 DOCX | 禁止 |
| `failed` | 系统或执行错误，且已安全回滚/隔离 | 保留证据 | 禁止 |

`deliverable` 是由 release state machine 计算的只读字段，调用方不能覆盖。

## 7. 计划、执行和验证流程

```text
1. Parse + canonicalize JobSpec
2. Acquire immutable input; verify hash
3. Preflight ZIP/OOXML security and protected-object inventory
4. Resolve capability manifests and strict-selected scope
5. Build/reuse immutable DocumentFacts
6. Request only required semantic decisions
7. Validate decision coverage, hashes, calibration and abstention
8. Build operation plan
9. Static scope/conflict/dependency/change-budget gate
10. Create isolated working copy + checkpoint
11. Execute deterministic operations transactionally
12. Attribute actual canonical OOXML diff to operations/capabilities
13. Run capability validators and global integrity gates
14. Run allowlisted Word finalizer; collect per-field report
15. Render and compare target-Word pages/layout
16. Compute RunResult v3 and delivery eligibility
17. Atomically publish only when deliverable=true
```

任何阶段失败都保留最后一个可信 checkpoint 和审计证据，不以已有 DOCX 覆盖最终状态。

## 8. 保真策略

### 8.1 默认不变量

- 不执行标点、空白或正文清洗。
- 作者可见业务文本逐 source ID 保持。
- 图片、音视频、嵌入对象和其他媒体字节保持。
- 宏、签名、修订、批注、SDT、OLE、关系、复杂域、脚注尾注和公式语义保持。
- 未选 capability 的 OOXML part/object/property 不发生 canonical 差异。

### 8.2 允许的表示变化

编号、域结果、目录页码等变化必须同时满足：

1. 用户显式选择对应 capability。
2. manifest 明确声明目标、属性和 representation change 类型。
3. business authored content 不变。
4. 目标 Word 版本的视觉结果在批准阈值内。
5. 保护语义和对象完整性通过。

### 8.3 严重度与门禁

| 严重度 | 示例 | 默认结果 |
|---|---|---|
| S0 | 内容、媒体、签名或保护对象被未授权改变 | `blocked`/`failed`，绝不交付 |
| S1 | 越权 OOXML 写、关系丢失、域危险更新、明显布局破坏 | `blocked`/`failed`，绝不交付 |
| S2 | 歧义分类、低 DPI、轻微视觉差异 | `review_required`，接受后才可重验 |
| S3 | 信息性建议 | 可通过，但进入报告 |

## 9. Word COM 与视觉后端

### 9.1 进程隔离

- 每个 Word finalization 使用独立受监管进程。
- 设置总超时、心跳和 cooperative cancellation。
- 总是记录 PID、Word 版本、字体环境、打开/保存/导出阶段。
- 正常关闭失败时进入受控清理；不得以吞异常的方式报告成功。
- 连续 10 个文档后，基线之外残留 WINWORD 为零。

### 9.2 域 allowlist

预检输出所有域的 part、Story、类型、指令哈希、嵌套关系和外部依赖。只更新 JobSpec 与策略共同允许的域，例如 TOC/PAGE/NUMPAGES；LINK、INCLUDETEXT、DDE 和未知域默认阻止或复核。报告必须逐域给出 `updated/skipped/blocked/failed`。

### 9.3 页面验证

- 使用受支持的 Word 版本刷新并导出 PDF。
- 将页面渲染为固定 DPI 的位图。
- 比较页数、版心、段落/表格/图形边界、溢出、遮挡和像素差。
- 将允许差异区域绑定到 operation target；非授权区域差异为 S1。
- Word/PDF/图像时间单独计量，不混入确定性规划指标。

## 10. Provider 与模型策略

### 10.1 统一接口

```python
class DecisionProvider(Protocol):
    provider_id: str
    contract_versions: set[str]

    def decide(
        self,
        request: SemanticDecisionRequestV2,
        policy: ModelPolicyV1,
    ) -> SemanticDecisionEnvelopeV2: ...
```

正式决策顺序：

1. OOXML facts 与 Rules 产生硬约束、候选角色和关系证据；硬事实不能被模型覆盖。
2. `deepseek-flash` 对其余对象分类。置信度低于 0.95、与强规则冲突、前两候选差小于 0.15、题注目标不唯一或首次 Schema/覆盖/hash 失败时升级。
3. `deepseek-v4-pro` 的置信度低于 0.97、仍与硬规则冲突或关系候选差小于 0.20 时进入人工预审。
4. 金标校准完成前，只有 Rules 与 Flash 一致的结论可以免预审；API 不可用时非硬事实全部转人工，禁止静默成功。

DeepSeek 使用 Responses API JSON Schema、非思考模式；默认端点为 `https://api.deepseek.com`。凭据只从 `DEEPSEEK_API_KEY` 或操作系统秘密存储读取，不进入网页、SQLite、日志或审计 ZIP。记录实际 model、system fingerprint、请求 hash 与 Schema 版本。

所有适配器必须实现相同的超时、重试、Schema、覆盖、hash、弃权和 provenance 语义。重试只用于可安全重放的瞬态失败；Schema 或 hash 失败不得换模型“猜一个答案”。

### 10.2 隐私路由

| 文档等级 | 默认路由 | 原文留存 |
|---|---|---|
| public | 允许经批准云模型 | 默认不留存 |
| internal | 云/本地按组织策略 | 默认不留存 |
| confidential | 本地/离线 | 禁止集中留存 |
| restricted | 规则/本地隔离环境 | 禁止网络与集中留存 |

模型只接收完成任务所需的文本/结构特征；首版不上传图片像素。原始文档和凭据不进入普通日志。每个远程请求都生成可审计的 feature manifest 和 content policy decision。

### 10.3 模型选择

不硬编码“最新模型”。在版本化人工金标集上至少比较 OpenAI、DashScope/Qwen 和一个本地候选，记录：

- 标题/显式题注精度。
- 角色 Macro-F1、层级准确率和关系绑定准确率。
- calibration error、弃权率和人工复核率。
- P50/P95 延迟、每文档成本、可用性和隐私等级。

选定后固定 provider/model/revision/prompt/schema；升级必须经过相同回归门。

## 11. 产品接口

### 11.1 CLI

```text
wordformatter capability list
wordformatter capability describe <id> [--version <semver>]
wordformatter job plan   --spec job.json
wordformatter job run    --spec job.json
wordformatter job verify --spec job.json --artifact styled.docx
```

本机 REST API：

```text
POST /api/v1/jobs
GET  /api/v1/jobs/{job_id}
POST /api/v1/jobs/{job_id}/plan
GET  /api/v1/jobs/{job_id}/reviews
POST /api/v1/jobs/{job_id}/reviews/{review_id}/decisions
POST /api/v1/jobs/{job_id}/run
POST /api/v1/jobs/{job_id}/verify
POST /api/v1/jobs/{job_id}/release-approval
GET  /api/v1/jobs/{job_id}/events
GET  /api/v1/jobs/{job_id}/artifacts/{kind}
```

状态由两个正交字段表达：`pipeline_status=passed|review_required|blocked|failed` 与 `release_status=not_ready|pending_approval|released`。生成 DOCX 不等于成功；只有验证通过、无未处理必要复核并存在绑定当前 artifact hash 的 `ReleaseApproval v1` 时，`deliverable=true`。

建议退出码：

| 状态 | 退出码 |
|---|---:|
| passed | 0 |
| review_required | 3 |
| blocked | 4 |
| failed | 1 |
| invalid spec/usage | 2 |

### 11.2 Windows 本机 Web

FastAPI + Jinja2 + 本地打包 HTMX 负责：

- 文件选择、DOCX ZIP 安全预检和云调用确认。
- 预置模式：“一键企业报告”“仅标题”“仅表格”“自定义”。
- 表格、图片、题注专用参数与 capability Schema 通用表单。
- SSE 分阶段进度、幂等取消和页面刷新后的状态恢复。
- 风险预审：只显示低置信、规则冲突、关系歧义和高风险对象。
- 最终确认：绑定 reviewer、JobSpec/plan/DOCX hash 和 gate snapshot。
- 明确区分工作区 DOCX 与正式 DOCX/审计 ZIP。

Web 默认只监听 `127.0.0.1`。未安装认证模块时，非 loopback 监听必须拒绝。任务在单独 worker process 中执行，Word COM 队列并发默认为 1；Web 层不直接操作 OOXML。

### 11.3 不交付 Skill

v1 不生成 Skill 目录或 ZIP，不保留 AgentSkill Provider。自动化调用使用版本化 REST API、CLI 或 Python `FormattingService`，三者共享状态机、复核和发布门。

### 11.4 人工复核与标注

- `ReviewItem v2` 绑定 stage、对象类型、source IDs、Rules/Flash/Pro 证据、候选、风险、允许动作、plan revision 和预览引用。
- `ReviewDecision v1` 采用 append-only 记录，支持接受、选择候选、覆盖标签、调参、跳过和阻断；revision/ETag 防止旧页面覆盖新计划。
- S0/S1 不能接受，blocking item 不能跳过；只有明确可人工接受的 S2 可在记录决定后重验。
- 每次人工决定生成本机 `FeedbackRecord v1`，只保存脱敏结构特征、模型分类和人工标签。首版不训练 LoRA、不自动切分数据集、不建设 registry，也不自动更新规则或 prompt。

### 11.5 规范交付

最终批准后只生成 `<原文件名>.formatted.docx` 与 `<原文件名>.audit.zip`。审计包包含 canonical JobSpec、分类决策、人工历史、capability/version、操作与 OOXML 差异归因、gate、批准及哈希；不得包含 API key、Authorization、原始模型响应正文或不必要的完整文档文本。PDF artifact/API/UI 槽位固定报告 `not_implemented`，HTTP 返回 `501 PDF_NOT_IMPLEMENTED`，不生成占位文件，也不阻止 DOCX 发布。

## 12. 可观测性、缓存与恢复

### 12.1 必需指标

- 每阶段 wall/CPU 时间和峰值内存。
- 每 capability 分析对象数、intent 数、operation 数和实际变化数。
- 模型请求数、token/成本、覆盖、hash、低置信和弃权。
- Word 域更新、分页、PDF 和视觉比较耗时。
- gate 状态、S0–S3 数量、交付资格。

### 12.2 Checkpoint

推荐阶段：`preflight`、`facts`、`semantics`、`plan`、`executed`、`word-finalized`、`verified`。checkpoint 包含输入、JobSpec、代码、capability、模型和上游 checkpoint 哈希。任何哈希不匹配都使下游缓存失效。

### 12.3 缓存

- Facts cache：`input_hash + parser_version`。
- Semantic cache：`feature_hash + provider/model/revision + prompt/schema`。
- Plan cache：`facts_hash + decision_hash + selected_manifest_hashes + config_hash`。
- 不缓存未通过 Schema/hash 的模型响应。
- 机密文档默认禁用持久内容缓存；可只留统计与不可逆哈希。

## 13. 安全边界

- ZIP bomb、路径穿越、异常压缩比和超大部件在解压前阻止。
- OOXML 外部关系默认不跟随；危险域默认不更新。
- API key 只从 secret source 注入，不写 JobSpec、日志和审计包。
- Provider 请求经过 egress allowlist；机密策略下网络为零。
- 临时工作区使用最小权限并有租约；交付是从已验证 artifact 的原子发布。
- 日志默认记录 hash、计数和对象 ID，不记录正文；调试采样需显式授权且脱敏。
- Capability 包若未来支持第三方安装，必须签名、固定版本并在受限进程中运行；v1 可先只允许内置包。

## 14. 架构依赖门禁

| From / To | L1 | L2 | L3 | L4 | L5 | L6 | L7 |
|---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| L1 Facts | — | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| L2 Semantics | ✓ | — | ✗ | ✗ | ✗ | ✗ | ✗ |
| L3 Capabilities | ✓ | ✓ | — | ✗ | ✗ | ✗ | ✗ |
| L4 Executor | ✓ | ✗ | contracts only | — | ✗ | ✗ | ✗ |
| L5 Verification | ✓ | contracts only | manifests | evidence only | — | ✗ | ✗ |
| L6 Application | ✓ | ✓ | ✓ | ✓ | ✓ | — | ✗ |
| L7 Adapters | contracts only | ✗ | manifests only | ✗ | result only | ✓ | — |

CI 必须生成 import graph、检查允许边和强连通分量。任何内核对 UI/CLI/Provider SDK/Word COM 的反向引用都失败。

## 15. 架构验收标准

### 保真

- 未授权 authored visible content、媒体和保护对象语义变化为零。
- 新增 S0/S1 与未接受 S2 均为零。
- 编号表示变化只在显式能力、预算、视觉和完整性门同时通过时发生。

### 解耦

- 每个 Capability 可在其余功能关闭时独立运行。
- 只有 manifest 声明的 part/object/property 变化。
- 依赖、冲突、越权写和变更预算均有契约测试。

### 模型

- 请求覆盖率和 source hash 匹配率 100%。
- 标题/显式题注精度 >=98%；整体 Macro-F1 >=95%。
- 不确定样本弃权或进入复核，不自动落地高风险写入。

### Word 与视觉

- 连续 10 个文档无残留 WINWORD 进程。
- 域更新为 allowlist 且逐域报告。
- 目标 Word 版本完成逐页像素/布局差异检查。

### 性能

- 典型 100 页预检/准备 P95 <30 秒。
- 300 页确定性规划与编译 P95 <90 秒、峰值 <=512 MiB。
- 1000 页 <15 分钟，或可从明确 checkpoint 恢复。
- 模型与 Word/PDF 时间分别统计。

### 产品

- 受支持企业报告集一键直接通过率 >=90%。
- 人工复核后可交付率 >=98%。
- 任一门禁失败都不会因 DOCX 已生成而被标记或复制为最终交付物。
