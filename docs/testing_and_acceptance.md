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

- Unit：有序块流、RawDocument、规则、Resolver、树、渲染计划、模板模块。
- Contract：request hash、决策覆盖、File/Callback 等价性、OpenAI Responses 严格 JSON Schema、DashScope 兼容 Chat JSON Object，以及 Agent Skill 默认禁用与版本化信封。
- Integration：真实 DOCX 的 prepare/process/compile、样式导入、原位格式化、重新打开和完整报告。
- Regression：企业示例的规范化角色/产物快照。
- Idempotence：对 `styled.docx` 再运行，比较文本 hash、media hash、对象计数、语义角色序列和操作失败数。
- Performance：1,000 段与 5,000 段完整链路，数据见 `performance_baseline.json`。

内容安全门禁逐项比较可见文本、段落、表格、图片关系、超链接、页眉页脚、分节、域、书签和 media hash，并验证 XML、关系目标、样式/编号依赖及 `python-docx` 重新打开。

企业示例故意包含尚未实现完整格式化的“参考文献”角色，所以最终状态是 `review_required`，但 Render 状态必须为 `passed`、失败操作为 0、内容完整性为 `passed`。这用于验证“安全透传并报告”，不是失败降级。

## 本次实测结果

- 基线：改造前 `23 passed`。
- 最终功能测试：`48 passed in 4.12s`。
- 标准库 `trace` 复跑：`48 passed in 16.93s`。
- 新增通用 Provider 模块行覆盖率 71%，默认关闭的 Agent Skill 桥接模块行覆盖率 88%；两条实际付费网络路径仍以 mock Contract 验收。

模板 UID 样式绑定与 Provider 契约修复后的功能回归为 `56 passed`。新增覆盖完整自动锚点、snapshot v2/v1 回放、permissive 模式模板缺失阻断、RenderTree 样式操作门禁、双向 linked-style 依赖，以及通用 Provider 的字段校验、重试和全零置信度拒绝。

模板权威稳定覆盖修复后的功能回归为 `64 passed`。新增覆盖同 ID 复用、跨样式类型原位置替换、额外默认样式降级、缺失依赖预检阻断、`block` 审计策略、`numId/abstractNumId` 稳定覆盖和连续导入幂等。实际 `unit_test.docx` 使用已保存的 95 条 DeepSeek 决策回放后为 `review_required`，Render 为 `passed`，7/7 角色绑定、93 次真实样式应用、0 次失败操作且内容完整性通过；第二次样式导入的新增数和替换数均为 0，文件 SHA-256 保持不变。

本机未安装 `pytest-cov`/`coverage`，且本次按离线要求没有下载依赖，所以使用 Python 标准库 `trace`。该数字是行覆盖率，不是 branch coverage；低覆盖模块主要是本次非正式主路径的历史 TXT/PDF/OCR/rebuild 兼容代码和异常分支。正式 workflow、DOCX adapter、block stream、decision orchestrator、feature builder、rule evidence、tree builder 与 style catalog 的逐模块结果为 93%—97%。

性能基线中，1,000 段总耗时 19.14 秒、Python 峰值 55.45 MiB；5,000 段总耗时 95.64 秒、峰值 275.60 MiB，完整性均通过且无失败操作。5 倍输入对应约 4.99 倍总耗时，未观察到明显全局 O(n²) 增长。完整阶段数据见 `performance_baseline.json`。
