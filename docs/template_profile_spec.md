# Template Profile Spec

Template input supports two modes:

- JSON profile: one complete JSON file. It does not copy Word styles. This is the default mainline template mode.
- DOCX bundle: a standard directory containing `template.docx` and `template_profile.json`.

DOCX bundles do not auto-normalize historical `styles.json` mappings. Template migration should produce a first-class `template_profile.json`.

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

## Mainline Boundary

The template loader only lives under `src/document_engine/template`. Historical template folders and misspelled filenames are not compatibility inputs for the enterprise branch.
