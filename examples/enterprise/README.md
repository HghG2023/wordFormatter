# 企业示例

该目录的 DOCX、PNG 和模板均由 `../build_enterprise_example.py` 本地生成，不含真实业务数据。

- `input.docx`：独立文档标题、1—6 级编号标题、长/短正文、图片、图题、表题、表格和未实现的参考文献角色。
- `template_package/template.docx`：使用 `Corp*` 自定义 style ID 的模板。
- `template_package/template_profile.json`：语义角色到唯一 style ID 的映射。
- `sample.png`：输入 DOCX 中的真实媒体资源。
- `example_run/styled.docx`：通过正式原位编译器生成的示例结果。

重新生成输入和模板：

```powershell
D:\Anaconda\python.exe examples\build_enterprise_example.py
```

完整运行方法见仓库根目录 README。验收时应检查 `content_integrity_report.json` 的文本、对象计数、media 和 package validation，而不只检查输出文件是否存在。
