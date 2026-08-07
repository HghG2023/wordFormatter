# 当前代码审计

审计日期：2026-07-29；分支：`feat/unified-table-formatting`；提交：`dfdc297286a25e978762c122263ad0971fd5a5de`。

## 主线边界

企业主线位于 `src/document_engine`，正式 CLI 为：

```powershell
python -m document_engine.cli.main
```

`workflow.process_document -> prepare_document -> compile_workspace` 是当前正式链路。`process_one()` 等兼容入口仍存在，不能再描述为“历史实现已全部移除”；新增功能和正式验收应只以 workflow/CLI 为准。

## 已接入能力

- DOCX ZIP/关系安全检查、有序块流、稳定 `SourceReference`、RawDocument、特征和规则证据。
- Provider 中立决策协议、rules-only、外部文件回放、OpenAI 兼容 Provider、全文标题层级校验、Resolver 与 DocumentTree。
- 真实模板 DOCX 样式目录、锚点、唯一 StyleBinding、依赖导入。
- RenderTree 驱动的原位编译与事务式 refinement；细节增强计划在 RenderTree 执行前并入操作图。
- 域/书签/编号/节/表格/图片/题注/页眉页脚/脚注尾注/微排版等处理器，以及 Word COM/LibreOffice/update-on-open 字段终结器。
- 内容、结构、媒体、关系、字段、布局和视觉报告；阻断时不原子发布。
- 统一表格配置 `examples/refinement/table-unified.yaml`，真实 PDR 可生成并执行 107 个表格配置操作。

## 2026-07-29 实际状态

自动测试为 `168 passed, 1 skipped in 22.21s`。以真实 PDR 和公司模板完整运行后，正式状态为 `review_required`，已发布 `styled.docx`。4227 个渲染操作成功、0 失败；132/132 有效包部件、1626/1626 段落、107/107 表格、39/39 节、68/68 图片关系和业务文本完整性均通过。107 张表均完成一次且仅一次顶部表头加粗，0 次位置无效。

当前结论是“复杂企业 DOCX 的端到端发布已验证，非阻断复核项仍需人工确认”。规则模式的全文标题校验报告 130 个异常来源；此外还有源文档既有 2 个断链引用及 14 个低 DPI 图片。

## 主要缺口

1. 规则模式识别出的 130 个标题结构异常需要人工确认，或在提供 AI 凭据后走仅降级复核；系统不会在无 AI 时强行升级标题。
2. 源文档 2 个断开的目录/引用目标需要文档责任人确认。
3. 14 个低于 150 DPI 的图片需要按用途判断是否替换高分辨率版本。
4. LibreOffice、Linux/macOS 和全 287 页视觉回归未执行；本次只抽查 10 页。
5. AI Provider 的标题降级路径已用回调 Provider 验证，本次真实规则模式没有在线 AI 运行证据。

详细证据见 `docs/testing/pdr_current_function_audit_20260729.md` 与 `docs/project_flow/`。
