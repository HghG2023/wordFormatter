# 测试与验收

## 自动测试

安装开发依赖后执行完整回归：

```powershell
python -m pip install -e ".[dev]"
python -m pytest -q
```

覆盖率检查：

```powershell
python -m pytest -q --cov=src/document_engine --cov-branch --cov-report=term-missing
```

测试目录的职责：

- `tests/unit/`：数据契约、规则、解析、配置校验、操作处理器和质量检查。
- `tests/integration/`：真实 DOCX 的 prepare/process/compile、样式导入、原位编译和重复执行。
- `tests/performance/`：显式运行的规模与性能基准，不属于默认回归门禁。
- `tests/fixtures/`：测试所需的稳定输入或快照；这里的 JSON 是测试夹具，不是运行过程产物。

带 `windows_word` 标记的测试要求 Windows、Microsoft Word 和 `pywin32`，默认环境不可用时会跳过：

```powershell
python -m pytest -q -m windows_word
```

## 代码门禁

提交前至少执行：

```powershell
python -m compileall -q src/document_engine
python -m pytest -q
git diff --check
```

仓库没有把某次本机运行生成的覆盖率、性能 JSON、审计报告或 DOCX 输出作为当前能力证明。这些文件应写入 `output/`，并保持在版本控制之外。

## DOCX 交付验收

自动测试通过只是代码门禁。代表性业务文档还应验证：

1. 正式 CLI 入口完成，`run_result.json` 状态符合预期。
2. `styled.docx` 能由 `python-docx` 和目标 Office 环境重新打开。
3. 可见文本变更与计划完全一致；未授权业务文本变更为零。
4. 段落、表格、图片、媒体 hash、关系、超链接、页眉页脚、节、域和书签符合计划预算。
5. 模板样式及编号依赖完整，没有丢失或歧义绑定。
6. 域更新策略与交付要求一致；需要新鲜页码时必须使用可验证的 Word/LibreOffice 后端。
7. 涉及分页、表格、浮动图片、分节或空段清理时，完成目标 Office 环境的页面级视觉检查。
8. `review_required` 中的每个项目由人工接受、修正或转为阻断，不能仅因输出文件存在而忽略。

## 性能基准

性能脚本必须显式指定位于 `output/` 下的结果路径，例如：

```powershell
python tests\performance\benchmark_enterprise_pipeline.py `
  --output output\benchmarks\enterprise_pipeline.json
```

性能数字与机器、Office 后端、文档结构和配置相关，不应写入长期说明作为固定能力承诺。
