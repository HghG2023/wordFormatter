# 测试与验收

## 本机命令

```powershell
cd D:\project\WF\wordFormatter
$env:PYTHONPATH='src'
D:\Anaconda\python.exe -m pytest -q
D:\Anaconda\python.exe -m trace --count --missing --summary `
  --coverdir .tracecov --ignore-dir D:\Anaconda --module pytest -q
```

测试覆盖以下层次：

- Unit：有序块流、RawDocument、规则、全文标题层级校验、Resolver、树、渲染计划、模板模块。
- Contract：request hash、决策覆盖、File/Callback 等价性、OpenAI Responses 严格 JSON Schema、DashScope 兼容 Chat JSON Object，以及 Agent Skill 默认禁用与版本化信封。
- Integration：真实 DOCX 的 prepare/process/compile、样式导入、原位格式化、重新打开和完整报告。
- Regression：企业示例的规范化角色/产物快照。
- Idempotence：对 `styled.docx` 再运行，比较文本 hash、media hash、对象计数、语义角色序列和操作失败数。
- Performance：1,000 段与 5,000 段完整链路，数据见 `performance_baseline.json`。

内容安全门禁逐项比较可见文本、段落、表格、图片关系、超链接、页眉页脚、分节、域、书签和 media hash，并验证 XML、关系目标、样式/编号依赖及 `python-docx` 重新打开。

企业示例故意包含尚未实现完整格式化的“参考文献”角色，所以最终状态是 `review_required`，但 Render 状态必须为 `passed`、失败操作为 0、内容完整性为 `passed`。这用于验证“安全透传并报告”，不是失败降级。

## 本次实测结果

当前提交 `dfdc297` 加工作区修复的全量回归为 `168 passed, 1 skipped in 22.21s`。

真实 PDR 验收结果为 `review_required`：

- 正式 CLI 已产生并发布 `styled.docx`。
- 4227 个渲染操作成功、0 失败；107 个表格微排版操作全部成功，且每张表的表头加粗最多执行一次。
- 内容、结构、媒体、关系和模板门禁通过；132/132 有效包部件、107/107 表格、68/68 图片关系保持一致。
- 全文 386 个标题统一比较后，130 个异常来源在规则模式下进入人工复核；AI 模式的仅降级回送路径已由单元测试覆盖。
- 2 个源文档既有断链引用和 14 个低 DPI 图片进入人工复核，0 个 blocking issue。
- Microsoft Word 只读渲染最终输出为 287 页；详细视觉检查只抽取指定 10 页，未见越界、重叠或边框丢失。

验收规则：单元测试通过不等于真实复杂 DOCX 可交付。只有正式入口成功发布、包/媒体/关系门禁全部通过、输出可重新打开并完成规定视觉抽样，才可标记为 Accepted。详情见 `docs/testing/pdr_current_function_audit_20260729.md`。
