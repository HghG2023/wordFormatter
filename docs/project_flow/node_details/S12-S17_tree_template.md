# S12-S17：语义树、模板和操作图

## S12/S13 DocumentTree — Verified

`build_document_tree` 只消费 resolved decisions，`validate_document_tree` 检查版本、层级、ID 和来源。正式 Renderer 不重新识别语义。本次 PDR 已生成并校验 `tree.json`。

## S14 模板解析 — Verified

公司模板已通过输入检查并快照，SHA-256 为 `5591E...ADB84`。`load_template_bundle`、`build_style_catalog` 和 validator 在正式 PDR 中完成，模板校验为 `valid`。

## S15 样式候选 — Verified

StyleCatalog、AnchorDetector 和样式/编号依赖导入读取真实 DOCX 定义，不靠视觉相近猜测。实际 PDR 的 11 个必需样式角色均完成映射。

## S16 StyleBinding — Verified

`StyleBindingResolver` 要求唯一 `style_id + style_name + style_type + template_hash`；缺失或冲突在 strict 模式阻断。本次已生成 `style_bindings.json`，11/11 必需角色完成绑定。

## S17 RenderTree + refinement — Verified

基础 RenderTree 由树/绑定驱动，`RefinementOrchestrator` 生成计划，`RefinementPlanCompiler` 将其合入同一操作图。本次默认只启用表格/图片，生成 734 个 refinement 意图；4227 个渲染操作全部成功，同段跨度未再假阻断。

下一状态条件：增加同一输入连续两次运行的幂等性验收和更多模板切换回归。
