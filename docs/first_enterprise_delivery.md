# 首个企业交付说明

本次交付完成了正式 DOCX 原位语义编译路径，并保留历史入口的兼容性。

## 已完成

- DOCX ZIP 安全检查、包清单和 body 有序块流。
- RawDocument v2、结构化 SourceReference、特征报告和可解释规则证据。
- Provider-neutral request/response、OpenAI-compatible/File/Callback/RuleOnly/Composite Provider，以及默认关闭的 Agent Skill 桥接契约。
- Resolver 的硬事实约束、文档标题冲突、六级标题修复、正文保护和图表题评分绑定。
- DocumentTree v3、恢复/校验以及未实现角色透传复核。
- StyleCatalog、严格 StyleBinding、依赖收集、样式/编号导入和冲突阻断。
- RenderTree v3、逐操作结果、完整审计链和 in-place DOCX 编译。
- 可见文本、图片、表格、关系、XML、样式和重新打开完整性门禁。
- `process`、`prepare`、`compile`、`validate-template` 和 `inspect-docx` CLI。
- 单元、Contract、集成、幂等、回归与性能基线。

## 已知限制

- 首次企业范围只接受 DOCX 进入正式高保真主链路；历史 TXT/Markdown 等适配器不作为本次验收主路径。
- 目录、参考文献、附录、公式题注等角色已注册但尚未实现完整排版；被识别时安全透传并要求复核。
- 不插入或重写 TOC/REF/SEQ/PAGEREF，不执行宏或模板内嵌代码。
- 不重新布局浮动对象，不执行图片缩放，复杂 Word 特性只保证不被删除并通过包级校验。
- OpenAI Responses 与 DashScope 兼容 Chat Provider 均使用 mock Contract 测试；真实付费 API、网络可用性和未来 Agent Skill 平台均不作为验收依赖。
- 性能基线证明 1,000/5,000 段处理近似线性，但不等同于宣称完成 1,000 页生产 SLA。

变更以分支 `feat/enterprise-docx-semantic-pipeline` 的最终提交为准。
