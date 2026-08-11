# Template Profile 规范

CLI 支持四种模板来源：

- `docx-template`：单个 DOCX。引擎扫描真实样式并建立本地样式锚点。
- `docx-bundle`：包含 `template.docx` 和 `template_profile.json` 的目录。
- `json-profile`：完整 JSON profile，不携带可复制的 Word 样式定义。
- `template-uid`：由 `build-template` 注册到 `template_repository` 的模板 UID。

未提供模板时，加载 `examples/templates/default/template_profile.json`。JSON profile 只描述逻辑映射；如果需要模板的字体、字号、段落、表格和编号定义，应使用 DOCX 模板、模板包或 UID。

## JSON 顶层结构

完整 JSON profile 必须包含：

```json
{
  "name": "enterprise-default",
  "version": "1.0",
  "styles": {},
  "numbering": {},
  "layout": {},
  "toc": {},
  "header_footer": {},
  "validation_rules": {},
  "refinement": {}
}
```

`refinement` 是可选扩展层；其值由 `RefinementConfig` 的严格配置校验器处理。

## 核心样式角色

```json
{
  "document_title": "Title",
  "heading.level_1": "Heading 1",
  "heading.level_2": "Heading 2",
  "heading.level_3": "Heading 3",
  "heading.level_4": "Heading 4",
  "paragraph.normal": "Normal",
  "caption.figure": "Caption",
  "caption.table": "Caption"
}
```

这些核心角色必须由模板自身提供，refinement fallback 不能代替。值可以是唯一 Word `style_id` 或能在目标 StyleCatalog 中唯一解析的样式名称。类型不匹配、同名歧义或缺失绑定不会被猜测；预检和正式编译都会阻断。

## 扩展样式角色与降级覆盖

Heading 5/6、`figure.container`、`table.normal`、公式题注、公式、附录、参考文献、脚注尾注、列表、代码和特殊段落样式属于扩展角色。启用目录后，还会核对配置范围内的 `toc.heading`、`toc.level_1`—`toc.level_9`；启用前置组件后，还会核对每个组件声明的 `required_style_roles`。

扩展角色按精确身份逐个验证，不采用百分比覆盖率。模板锚点、模板 profile 精确映射或真实 Word 样式目录均可提供覆盖；模板确实没有该角色时，只有以下条件同时满足才可由 refinement fallback 证明覆盖：

- `refinement.enabled: true`；
- `style_fallbacks.enabled: true`；
- 角色存在完整且通过 schema 校验的 fallback 定义；
- 对目录、前置组件等动态角色，相应功能已启用。

显式模板映射如果指向不存在、歧义或类型不匹配的样式，仍然阻断，不能用 fallback 掩盖。`reference.normal` 不属于当前语义角色注册表，不是必需角色；旧 profile 中的 `appendix.normal` 仅作为 `appendix.heading` 的兼容别名解析，新配置应使用 `appendix.heading`。

## 编号与布局

```json
{
  "numbering": {
    "heading_formats": {"1": "{n}", "2": "{n}", "3": "{n}"},
    "asset_formats": {"figure": "图{n}", "table": "表{n}", "formula": "({n})"},
    "reset_assets_by_chapter": true
  },
  "layout": {
    "page_break_before_heading_1": false,
    "keep_heading_with_next": true,
    "keep_caption_with_asset": true,
    "fit_images_to_page_width": true,
    "max_image_width_inches": 6.0,
    "repeat_table_header": true,
    "insert_toc": false
  }
}
```

详细的标题/题注编号和页面策略放在 `refinement` 中时，模板已有定义优先，配置只作为缺失时的降级层。

## 目录、页眉页脚和校验

```json
{
  "toc": {"enabled": false, "levels": "1-3"},
  "header_footer": {"enabled": false, "source": "template_docx"},
  "validation_rules": {
    "require_toc": false,
    "require_header_footer": false,
    "fail_on_missing_style": true
  }
}
```

`header_footer.source` 只允许 `template_docx`、`json` 或 `none`。

## 验证

只校验模板时，核心完整但模板自身缺少扩展角色会返回 `review_required`（退出 `3`）：

```powershell
wordformatter validate-template --template template-package --template-type docx-bundle
```

同时传入 refinement 可证明扩展角色的降级覆盖：

```powershell
wordformatter validate-template `
  --template template-package `
  --template-type docx-bundle `
  --refinement-profile examples\refinement\full-micro-architecture.yaml
```

校验状态为：无未解决问题时 `passed`/`0`；只有未提供 refinement 导致的扩展覆盖未证明时 `review_required`/`3`；核心缺失、显式模板映射错误，或已提供的 refinement/fallback 禁用、缺失、无效时 `blocked`/`4`。结果保留 `valid` 字段，但仅 `passed` 时为 `true`。这只调整模板预检的状态分级，正式 Apply 对文档实际使用角色的严格绑定门禁保持不变。

JSON profile 需要目标 DOCX 才能核对真实样式：

```powershell
wordformatter validate-template `
  --template template_profile.json `
  --template-type json-profile `
  --input-docx input.docx
```

模板包不会读取历史 `styles.json` 别名；目录必须使用 `template_profile.json`。
