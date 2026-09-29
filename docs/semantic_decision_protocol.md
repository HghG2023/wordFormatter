# 语义决策协议

协议由 `StructureDecisionRequest` 与 `StructureDecisionResponse` 定义，当前版本分别为 `structure-decision-request-v1` 和 `structure-decision-response-v1`。

Request 包含 `document_id`、文档摘要、允许角色、按源顺序排列的 blocks、上下文窗口、规则证据和全局约束。`request_hash` 是去除自身后的 canonical JSON SHA-256；任何字段变化都会导致 hash 变化。

Response 必须回传同一 `request_hash`，为每个 `must_decide` block 提供且只提供一个 decision。每个 decision 只包含：

```json
{
  "source_id": "src_000001",
  "role": "heading.level_1",
  "level": 1,
  "confidence": 0.96,
  "reason_codes": ["numbered_heading"],
  "alternatives": []
}
```

所有字段必须显式存在且类型正确，`reason_codes` 至少包含一个非空短代码。未知 source_id、缺失 block、重复 source_id、未知角色、越界置信度、整批零置信度、对象类型不兼容以及 heading role/level 不一致都会被拒绝。协议不接受 Word style name，也不保存模型长思维过程。

## Provider

- `RuleOnlyDecisionProvider`：确定性离线基线。
- `FileDecisionProvider`：回放人工或离线模型写出的 UTF-8 JSON。
- `CallbackDecisionProvider`：把进程内 callable 翻译到中立协议。
- `OpenAICompatibleProvider`：统一适配 OpenAI Responses 或兼容 Chat Completions；`openai` 使用严格 JSON Schema，`dashscope` 默认使用 JSON Object 并继续接受本地完整契约校验。
- `OpenAIProvider`：保留的向后兼容入口，委托给通用 Provider。
- `DeepSeekHybridDecisionProvider`：一等 DeepSeek 适配器；Rules 固定硬事实，Flash 常规分类，Pro 只处理升级对象，不确定项产生显式人工复核。
- `CompositeDecisionProvider`：混合模式组合主 Provider 与显式 permissive fallback。

Provider 响应默认有 10 MiB 上限。OpenAI Responses 适配器默认 `store=False`；兼容 Chat 路径只发送标准 JSON Object 参数。`thinking_mode` 为 `enabled` 或 `disabled` 时，Chat Completions 通过 `extra_body.thinking.type` 传递；Responses 没有明确兼容映射，因此非默认值会返回配置错误。JSON 或契约校验失败会在配置的重试次数内重新请求并补充格式纠正提示；最终仍失败时返回 `AI_PROVIDER_RESPONSE_INVALID`。`hybrid-permissive` 可显式回退 RuleOnly 并记录审计警告，`hybrid-strict` 不回退。密钥仅从环境读取，CLI 的 provider config 允许 `api_key_env` 名称但拒绝任何实际 secret/token/password 值。远程 `base_url` 必须使用 HTTPS，HTTP 仅允许回环地址。批次事件只记录序号、块数、请求/响应字节数、重试、耗时、Provider、模型、API 风格和 thinking 枚举，不记录 prompt、响应正文或认证值。

## Resolver

Provider 输出不得直接进入 Tree Builder。首次识别后，系统先对全文标题大纲执行统一校验，比较层级跳跃、可见编号深度、编号句/列表形态、同级格式离群和样式层级冲突。AI 模式只把异常标题发送到第二次“仅降级”复核，允许保持当前层级、降到更深层级或降为 `paragraph.normal`，禁止升级；规则模式和外部文件模式不擅自改判，而是输出 `heading_hierarchy_report.json` 并标记复核。Resolver 随后强制表格、图片容器和未知对象事实，保护全局校验已标记的标题不被旧的跳级修复再次提升，并记录原始决策、最终决策、repair code/reason 和 confidence delta。

## DeepSeek JSON Output

正式 DeepSeek 路径使用 Responses API、JSON Schema 和非思考模型：常规 `deepseek-flash`，升级 `deepseek-v4-pro`，默认端点 `https://api.deepseek.com`。不硬编码已淘汰的 `deepseek-chat`/`deepseek-reasoner`。凭据只读 `DEEPSEEK_API_KEY`（或操作系统秘密存储），不允许网页输入、SQLite 持久化或日志输出。

Flash 置信度低于 0.95、与强规则冲突、候选差小于 0.15、题注目标不唯一或首次 Schema/覆盖/hash 失败时升级 Pro。Pro 置信度低于 0.97、仍与硬规则冲突或关系差小于 0.20 时进入人工预审。金标校准前，只有 Rules 与 Flash 一致的结果可以免预审；DeepSeek 不可用时非硬事实全部转人工，禁止静默假装成功。

每个批次在接受前执行完整中立契约校验，包括必填字段、来源 ID 覆盖、重复或未知 ID、允许角色、标题层级、置信度和理由码。契约失败时，下一次重试会收到具体缺失字段或来源 ID，而不是笼统的格式提示。最终仍失败时保持 `AI_PROVIDER_RESPONSE_INVALID`，不把不完整决策传入 Resolver。
