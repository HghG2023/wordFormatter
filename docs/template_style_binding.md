# 模板与精确 StyleBinding

DOCX 模板包由 `template.docx` 和 `template_profile.json` 组成。StyleCatalog 记录每个样式的 `style_id`、显示名、类型、OOXML、basedOn/next/link 依赖和编号引用，并用模板文件 hash 固定目录版本。

正式渲染前，实际使用的语义角色必须解析为唯一绑定：

```text
semantic_role
style_id
style_name
style_type
template_uid
template_hash
binding_source
dependencies
```

解析顺序是 profile 中的明确候选，其次是已确认的锚点。逗号拼接候选、同名歧义、类型不匹配或缺失样式均不会被猜测。严格模式抛出 `TEMPLATE_STYLE_MISSING`/绑定错误并停止编译。

原位编译器只导入本次所需样式及传递依赖。相同定义会复用；同一 ID 不同定义、缺失依赖和编号冲突会阻断。每次赋值后执行 `style_id` 与名称双重验证，并记录请求值和实际值。

企业示例映射覆盖独立文档标题、1—6 级标题、正文、图片容器、图题、表题和表格样式。未实现角色不会强行绑定到近似样式。
