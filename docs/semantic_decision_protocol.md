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

未知 source_id、缺失 block、重复 source_id、未知角色、越界置信度、对象类型不兼容以及 heading role/level 不一致都会被拒绝。协议不接受 Word style name，也不保存模型长思维过程。

## Provider

- `RuleOnlyDecisionProvider`：确定性离线基线。
- `FileDecisionProvider`：回放人工、Agent 或离线模型写出的 UTF-8 JSON。
- `CallbackDecisionProvider`：把进程内 callable 翻译到中立协议。
- `OpenAICompatibleProvider`：统一适配 OpenAI Responses 或兼容 Chat Completions；`openai` 使用严格 JSON Schema，`dashscope` 默认使用 JSON Object 并继续接受本地完整契约校验。
- `OpenAIProvider`：保留的向后兼容入口，委托给通用 Provider。
- `AgentSkillDecisionProvider`：未来 Agent Skill 的版本化调用信封；当前不进入 CLI 且默认禁用，启用后仍必须返回同一中立 Response。
- `CompositeDecisionProvider`：混合模式组合主 Provider 与显式 permissive fallback。

Provider 响应默认有 10 MiB 上限。OpenAI Responses 适配器默认 `store=False`；兼容 Chat 路径只发送标准 JSON Object 参数。密钥仅从环境读取，CLI 的 provider config 允许 `api_key_env` 名称但拒绝任何实际 secret/token/password 值。远程 `base_url` 必须使用 HTTPS，HTTP 仅允许回环地址。

## Resolver

Provider 输出不得直接进入 Tree Builder。Resolver 会强制表格、图片容器和未知对象事实，修复确定的标题层级跳跃，标记多文档标题、低置信度与歧义图表题绑定，并把每次修复记录为原始决策、最终决策、repair code/reason 和 confidence delta。
