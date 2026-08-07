# Refinement configuration

Configuration precedence is: explicit CLI/profile values, template profile, document-genre rules, company rules, then engine defaults. Existing callers remain compatible: refinement is disabled when no layer opts in.

Use `--refinement-profile examples/refinement/company-report.yaml` or set `template_profile.refinement`. In strict mode, unknown keys are rejected.

## Top-level controls

| Key | Values | Meaning |
|---|---|---|
| `enabled` | boolean | Enables inventory, planning, execution, finalization, and refinement gates. |
| `mode` | `apply`, `dry_run`, `audit_only` | Apply changes, emit a plan only, or inventory/audit without output. |
| `strict` | boolean | Converts unsafe or ambiguous conditions into blockers where specified. |
| `fail_on_unplanned_change` | boolean | Blocks publication when observed effects exceed the plan. |
| `retain_failure_snapshot` | boolean | Retains a hidden partial DOCX snapshot after a blocked transaction for controlled diagnostics. |

Feature sections are `heading_numbering`, `caption`, `cross_reference`, `toc`, `section`, `table`, `image`, `formula`, `typography`, `front_matter`, `header_footer`, `list_formatting`, `paragraph_types`, `footnote_endnote`, `appendix`, and `bibliography`. Every section has an `enabled` flag and feature-specific policy.

`native_inventory` controls header/footer and footnote/endnote scanning and broken nested-field rejection. `field_update` selects `auto`, `word_com`, `libreoffice`, `update_on_open`, or `none`, plus fallback, freshness requirement, timeout, and PDF export. `quality` selects broken-reference, duplicate-bookmark, field-error, package-damage, PDF, and visual-regression gates.

## CLI examples

```powershell
python -m document_engine.cli.main process `
  --input input.docx `
  --template examples/enterprise/template_package `
  --template-type docx-bundle `
  --output output `
  --recognition-mode rules-only `
  --provider rule-only `
  --refinement-profile examples/refinement/company-report.yaml `
  --refinement-mode dry-run
```

For a headless environment, set `field_update.backend: update_on_open` and `require_fresh_results: false`. For a controlled Windows delivery runner, use `word_com` and require fresh results.

## Unified table preset

`examples/refinement/table-unified.yaml` is the explicit document-wide table profile. The safe engine default uses the same template-first table policy whenever refinement is enabled; legacy callers with refinement disabled remain unchanged. It applies without rebuilding table structure or column widths. The profile provides:

- automatic one- or two-level header detection restricted to contiguous rows at the top, one table-level bold pass, and repeating header rows;
- template-owned fonts and font size by default (`fonts: {}` and `font_size_pt: null`); explicit profiles may override them;
- zero left, right, first-line, and hanging indentation in every cell paragraph;
- horizontal and vertical centering, single line spacing, zero paragraph spacing, consistent cell margins, and wrapping;
- exact-manifest cleanup of cell-edge spaces, redundant interior spaces, tabs, manual line breaks, and redundant empty cell paragraphs;
- a keep-row-together pagination policy by default, with optional `auto` and `allow` modes for unusually tall data rows.

Set `table_defaults.header_rows` to a positive integer when automatic detection is not appropriate. `header_position` defaults to `top`, `max_header_rows` defaults to 2, and `header.max_cell_characters` defaults to 48 so an implausibly long header cannot trigger disruptive bold reflow. `style_name` may be omitted to preserve each table's current Word table style. The outer `micro_typography.enabled` switch remains off by default; when micro-typography is enabled, its nested table policy is on and template-first, while cleanup, language rewrites, blank-paragraph deletion, and unrelated enhancements remain off unless explicitly configured.
