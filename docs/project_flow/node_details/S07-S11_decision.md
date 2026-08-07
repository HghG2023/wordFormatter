# S07-S11：Evidence、决策与复核

## S07 Evidence — Verified

`rule_evidence.generate_rule_evidence` 和 `decision_orchestrator.build_decision_request` 生成可解释证据及 canonical hash。最新 ruleset 支持中文无空格的小数标题和图/表题模式。

## S08 Rules — Verified

`RuleOnlyDecisionProvider.decide` 已接入正式 provider 选择。本次 PDR 以 rules-only 实际执行，识别摘要覆盖文档标题、5 级标题、图/表题、正文、表格和 passthrough 对象。

## S09 AI — Implemented（本次未选择）

OpenAI、DashScope 和 OpenAI-compatible Provider 及 Composite 回退有契约测试。首次识别后，只把全文校验发现的异常标题送入 `downgrade_only` 第二次复核；允许保持、降到更深层级或降为正文，禁止升级。当前任务没有网络调用或 AI 结果；该路径已由回调 Provider 单元测试覆盖，Agent Skill 契约仍未注册 CLI。

## S10 Resolver — Verified

`heading_hierarchy` 先统一比较全文 386 个标题的层级跳跃、编号深度、列表形态、同级格式和样式冲突，再由 `resolve_decisions` 执行对象硬约束、标题唯一性和正文保护。规则模式不会把已标记异常的标题再次确定性升级。本次真实 PDR 已产生 `heading_hierarchy_report.json` 和 `resolved_decisions.json` 并进入 DocumentTree。

## S11 人工复核 — Implemented

正式 PDR 已生成 JSON/HTML 复核数据。最终有 250 个 required review，其中包括 130 个标题结构异常（112 个列表型、13 个跳级、5 个格式离群），源断链引用和低 DPI 图片也均可定位；当前仍缺少人工决定写回和回放 UI。

下一状态条件：为人工/AI 标题降级决定增加签署、写回和回放能力，并继续扩充关键标题、图题、表题和宽表基线。
