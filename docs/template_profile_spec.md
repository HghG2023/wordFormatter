# Template Profile Spec

Template input supports two modes:

- DOCX bundle: fixed default directory `FormatProcess/tamplates`, containing `tamplate.docx`, `styles.json`, and `reflection.json`.
- JSON profile: one complete JSON file. It does not copy Word styles.

For DOCX bundles, `template.docx` is preferred when present; otherwise the legacy `tamplate.docx` is used.

## JSON Profile Required Sections

- `name: string`
- `version: string`
- `styles: object`
- `numbering: object`
- `layout: object`
- `toc: object`
- `header_footer: object`
- `validation_rules: object`

## Style Keys

```json
{
  "heading.level_1": "Heading 1",
  "heading.level_2": "Heading 2",
  "heading.level_3": "Heading 3",
  "paragraph.normal": "Normal",
  "caption.figure": "Caption",
  "caption.table": "Caption",
  "caption.formula": "Caption",
  "table.normal": "Table Grid",
  "reference.normal": "Normal",
  "appendix.normal": "Heading 1"
}
```

Missing style mappings are not ignored. They are written into `quality_report.json`.

## Numbering

```json
{
  "heading_formats": { "1": "{n}", "2": "{n}", "3": "{n}" },
  "asset_formats": { "figure": "图{n}", "table": "表{n}", "formula": "({n})" },
  "reset_assets_by_chapter": true
}
```

## Layout

```json
{
  "page_break_before_heading_1": false,
  "keep_heading_with_next": true,
  "keep_caption_with_asset": true,
  "fit_images_to_page_width": true,
  "max_image_width_inches": 6.0,
  "repeat_table_header": true,
  "insert_toc": false
}
```

## TOC, Header/Footer, Validation

```json
{
  "toc": { "enabled": false, "levels": "1-3" },
  "header_footer": { "enabled": false, "source": "template_docx" },
  "validation_rules": {
    "require_toc": false,
    "require_header_footer": false,
    "fail_on_missing_style": false
  }
}
```

`header_footer.source` must be one of `template_docx`, `json`, or `none`.

## Legacy Mapping

`FormatProcess/tamplates/styles.json` is normalized as:

- `heading_1` -> `heading.level_1`
- `heading_2` -> `heading.level_2`
- `heading_3` -> `heading.level_3`
- `heading_4` -> `heading.level_4`
- `paragraph` -> `paragraph.normal`
- `table` -> `caption.table`
- `image` -> `caption.figure`
