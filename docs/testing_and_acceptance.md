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
- Contract：request hash、决策覆盖、File/Callback 等价性、OpenAI Responses API mock 和严格 JSON schema。
- Integration：真实 DOCX 的 prepare/process/compile、样式导入、原位格式化、重新打开和完整报告。
- Regression：企业示例的规范化角色/产物快照。
- Idempotence：对 `styled.docx` 再运行，比较文本 hash、media hash、对象计数、语义角色序列和操作失败数。
- Performance：1,000 段与 5,000 段完整链路，数据见 `performance_baseline.json`。

内容安全门禁逐项比较可见文本、段落、表格、图片关系、超链接、页眉页脚、分节、域、书签和 media hash，并验证 XML、关系目标、样式/编号依赖及 `python-docx` 重新打开。

企业示例故意包含尚未实现完整格式化的“参考文献”角色，所以最终状态是 `review_required`，但 Render 状态必须为 `passed`、失败操作为 0、内容完整性为 `passed`。这用于验证“安全透传并报告”，不是失败降级。

## 本次实测结果

- 基线：改造前 `23 passed`。
- 最终功能测试：`38 passed in 4.03s`。
- 标准库 `trace` 复跑：`38 passed in 16.81s`。
- 对 78 个被导入的 `document_engine` 模块汇总：4,479 / 5,360 个可执行行被执行，行覆盖率 83.56%。

本机未安装 `pytest-cov`/`coverage`，且本次按离线要求没有下载依赖，所以使用 Python 标准库 `trace`。该数字是行覆盖率，不是 branch coverage；低覆盖模块主要是本次非正式主路径的历史 TXT/PDF/OCR/rebuild 兼容代码和异常分支。正式 workflow、DOCX adapter、block stream、decision orchestrator、feature builder、rule evidence、tree builder 与 style catalog 的逐模块结果为 93%—97%。

性能基线中，1,000 段总耗时 19.14 秒、Python 峰值 55.45 MiB；5,000 段总耗时 95.64 秒、峰值 275.60 MiB，完整性均通过且无失败操作。5 倍输入对应约 4.99 倍总耗时，未观察到明显全局 O(n²) 增长。完整阶段数据见 `performance_baseline.json`。
