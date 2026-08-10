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

## 必需样式角色

```json
{
  "document_title": "Title",
  "heading.level_1": "Heading 1",
  "heading.level_2": "Heading 2",
  "heading.level_3": "Heading 3",
  "heading.level_4": "Heading 4",
  "heading.level_5": "Heading 5",
  "heading.level_6": "Heading 6",
  "paragraph.normal": "Normal",
  "figure.container": "Normal",
  "caption.figure": "Caption",
  "caption.table": "Caption",
  "caption.formula": "Caption",
  "table.normal": "Table Grid",
  "reference.normal": "Normal",
  "appendix.normal": "Heading 1"
}
```

值可以是唯一 Word `style_id` 或能在目标 StyleCatalog 中唯一解析的样式名称。类型不匹配、同名歧义或缺失绑定不会被猜测；正式编译会生成诊断并阻断必需角色。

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

模板包或 DOCX：

```powershell
wordformatter validate-template --template template-package --template-type docx-bundle
```

JSON profile 需要目标 DOCX 才能核对真实样式：

```powershell
wordformatter validate-template `
  --template template_profile.json `
  --template-type json-profile `
  --input-docx input.docx
```

模板包不会读取历史 `styles.json` 别名；目录必须使用 `template_profile.json`。
