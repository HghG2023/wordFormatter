# 企业交付能力与限制

当前基线：2026-07-29，`dfdc297`。

## 已交付代码能力

- DOCX ZIP/关系安全检查、包清单、body 有序块流、RawDocument v2 和结构化 SourceReference。
- 特征、规则证据、Provider-neutral 决策、全文标题层级校验、Resolver、DocumentTree v3。
- 真实模板 StyleCatalog、锚点、严格 StyleBinding 和样式/编号依赖导入。
- RenderTree v3、refinement 原生清单/计划/操作图、事务执行和原子发布。
- 标题/附录编号、TOC、SEQ/REF/PAGEREF、节/页码、页眉页脚、列表、表格、图片、题注、公式、注释和微排版处理器。
- Word COM、LibreOffice、update-on-open 字段后端，以及字段新鲜度状态。
- 业务文本、精确变更、对象数、包部件、媒体、关系、字段、布局和视觉报告门禁。
- 模板优先的表格默认配置：顶部连续 1–2 行表头校验、每表单次加粗、重复表头、自动行拆分、内容感知对齐和单元格边距；不默认覆盖样式、字体、字号或列宽。

## 当前交付状态与限制

- 真实 PDR 已完成公司模板绑定、107 个表格处理、图片审计、完整性门禁和 `styled.docx` 发布，状态为 `review_required`。
- 386 个标题完成全文统一比较；规则模式保守报告 130 个异常来源，AI 模式只允许异常标题保持或降级，禁止升级。
- 2 个断链引用来自源文档且没有新增或恶化；14 个图片低于 150 DPI，交付前需人工确认。
- 默认只启用表格和图片增强；其他增强不设置默认配置，以模板和显式配置为主。
- 输出只抽查 10 页，未执行全 287 页、Linux/macOS 或 LibreOffice 视觉验收。
- AI Provider 的实现和标题仅降级路径有契约/回调测试，但本次 rules-only 测试不构成在线 AI 可用性证明。
- PDF/OCR 高保真输入、宏执行、浮动对象重排、Linux/macOS 和 LibreOffice 真实运行不在当前已验收范围。

自动测试通过不等于无需复核。正式发布仍必须通过包/媒体门禁、重新打开和规定页面视觉检查；本次均已完成到 `review_required`。详见 `docs/testing/pdr_current_function_audit_20260729.md`。
