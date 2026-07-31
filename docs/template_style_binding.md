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

解析顺序是 profile 中的明确候选，其次是已确认的锚点。逗号拼接候选、同名歧义、类型不匹配或缺失样式均不会被猜测。无论 AI 识别使用 strict 还是 permissive，DocumentTree 实际使用的每个样式角色都必须精确绑定；缺失时写出 `style_bindings.json` 诊断并以 `TEMPLATE_STYLE_MISSING` 停止编译。

原位编译器把实际绑定样式、递归 `basedOn/next/link` 依赖，以及模板中的段落、字符、表格、编号默认样式视为模板负责范围。默认 `style_conflict_policy=replace-template-owned`：目标不存在同 ID 时导入，定义相同时复用，定义不同时在原 XML 位置按模板定义稳定替换；不会生成新 ID，也不会删除模板范围外的源样式。目标中的额外同类型默认样式只移除 `default=1` 标志。`--style-conflict-policy block` 保留旧式审计阻断行为。

样式闭包引用的 `numId` 和 `abstractNumId` 使用相同的导入、复用和原 ID 稳定覆盖策略。所有样式、默认样式、依赖和编号引用先完成预检，之后才写入任务副本；临时 DOCX 重新打开并通过包结构、唯一默认样式、依赖和编号验证后才原子替换。第二次导入会全部复用，导入数与替换数均为零。

RenderTree 会再次验证每个样式角色具有 `style_binding` 及对应的 `apply_paragraph_style`/`apply_table_style` 操作。`run_result.render_summary` 同时报告必需角色数、已绑定角色数、真实样式应用操作数，以及样式导入、覆盖、复用数量，不能用 `preserve_object` 成功替代样式应用成功。

企业示例映射覆盖独立文档标题、1—6 级标题、正文、图片容器、图题、表题和表格样式。未实现角色不会强行绑定到近似样式。
