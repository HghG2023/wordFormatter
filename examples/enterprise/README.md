# 企业 DOCX 示例

该目录的 DOCX、PNG 和模板由 `examples/build_enterprise_example.py` 生成，不包含真实业务数据。

- `input.docx`：包含标题、1–6 级标题、正文、图片、题注、表格和参考文献等结构。
- `template_package/template.docx`：带 `Corp*` 自定义样式 ID 的模板 DOCX。
- `template_package/template_profile.json`：语义角色到唯一样式 ID 的配置。
- `sample.png`：输入 DOCX 使用的示例媒体。

重新生成示例：

```powershell
python examples\build_enterprise_example.py
```

执行规则模式：

```powershell
wordformatter process `
  --input examples\enterprise\input.docx `
  --template examples\enterprise\template_package `
  --template-type docx-bundle `
  --output output `
  --recognition-mode rules-only
```

运行结果位于 `output/` 下的独立工作区，不提交到仓库。验收时应检查 `run_result.json`、内容/结构完整性报告和质量报告，而不只检查 `styled.docx` 是否存在。
