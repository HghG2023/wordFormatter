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

`examples/refinement/table-unified.yaml` is the opt-in document-wide table preset. It applies to every table without rebuilding table structure or column widths. The preset provides:

- automatic one- or two-level header detection, bold headers, and repeating header rows;
- SimSun (`宋体`) for East Asian text, Times New Roman for Western text, and 10.5 pt (`五号`) sizing;
- zero left, right, first-line, and hanging indentation in every cell paragraph;
- horizontal and vertical centering, single line spacing, zero paragraph spacing, consistent cell margins, and wrapping;
- exact-manifest cleanup of cell-edge spaces, redundant interior spaces, tabs, manual line breaks, and redundant empty cell paragraphs;
- a keep-row-together pagination policy by default, with optional `auto` and `allow` modes for unusually tall data rows.

Set `table_defaults.header_rows` to a positive integer when automatic detection is not appropriate. `style_name` may be omitted to preserve each table's current Word table style. The table preset is disabled in engine defaults and must be enabled explicitly because it intentionally overrides direct table-cell formatting across the document.
