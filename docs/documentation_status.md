# 文档状态索引

更新日期：2026-07-29。本页用于避免把历史基线误认为当前能力。

## 当前事实来源

| 主题 | 文件 |
|---|---|
| 当前代码状态 | `current_code_audit.md` |
| 当前实现与限制 | `first_enterprise_delivery.md`、根目录 `implementation_report.md` |
| 当前测试与验收 | `testing_and_acceptance.md` |
| 当前 PDR 详细审计 | `testing/pdr_current_function_audit_20260729.md` |
| 当前视觉检查 | `testing/pdr_actual_docx_visual_validation.md` |
| 24 节点唯一结构化状态 | `project_flow/flow_registry.yaml` |
| 当前/真实/目标流程与差距 | `project_flow/current_flow.md`、三份 `.mmd`、`flow_gap_report.md` |
| 下一步决策 | `development_roadmap.md`、`implementation_plan.md`、`project_flow/next_decision_report.md` |
| 当前使用方式 | `usage.md`、`configuration/`、`operations/` |

## 历史记录

以下文件保留当时测试、性能或设计事实，不应覆盖当前来源：

- `first_enterprise_delivery_baseline.md`
- `implementation/refinement_baseline_audit.md`
- `implementation/micro_typography_phase2_baseline.md`
- `testing/micro_typography_test_report.md`
- `testing/micro_typography_test_matrix.md`
- `testing/micro_typography_performance_report.md`
- 根目录 `todo.md`
- `adr/` 与 `migration/`（设计决策和迁移记录）

历史文件顶部已加状态说明；其中的旧提交、测试数量和 257 页 PDR 数据仍保留，以保证审计可复现。

## 当前基线一句话

`dfdc297` 加当前工作区修复的测试为 `168 passed, 1 skipped`；真实 PDR 在新增全文标题校验和表头单次加粗保护后重新发布 `styled.docx`，状态 `review_required`，4227 个操作成功、0 失败，所有 blocking 完整性门禁通过。
