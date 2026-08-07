# Refinement example

`company-report.yaml` enables the complete policy surface while choosing the portable update-on-open fallback. Start with a dry run:

```powershell
python -m document_engine.cli.main process `
  --input examples/enterprise/input.docx `
  --template examples/enterprise/template_package `
  --template-type docx-bundle `
  --output output/refinement-dry-run `
  --recognition-mode rules-only `
  --provider rule-only `
  --refinement-profile examples/refinement/company-report.yaml `
  --refinement-mode dry-run `
  --review-report output/refinement-review.html
```

Inspect `document_refinement_plan.json`, `refinement_validation_report.json`, `review_items.json`, and the HTML review report. Remove `--refinement-mode dry-run` to apply after review. Add `--field-update-backend word-com --require-fresh-fields --render-pdf` only on a validated Word runner.

Redacted representative artifacts are included as `example-dry-run-result.json`, `example-review-items.json`, and `example-review-report.html`. IDs, hashes, paths, timings, and review counts in a real run are generated from its source and environment.

## Unified table profile

`table-unified.yaml` is the template-first table profile. It preserves table style, fonts, font size, and existing widths; limits automatic headers to contiguous top rows (two maximum), applies header bold once per table with a 48-character cell guard, enables repeated validated headers, `auto` row splitting, content-aware horizontal alignment, vertical centering, paragraph normalization, and cell margins; and leaves table-scoped text cleanup disabled. Other enhancement plugins are not enabled by this profile.

```powershell
python -m document_engine.cli.main process `
  --input path\to\input.docx `
  --template templates\enterprise-tamplate\enterprise_tamplate.docx `
  --template-type docx-template `
  --output output `
  --recognition-mode rules-only `
  --provider rule-only `
  --strict `
  --refinement-enabled `
  --refinement-mode apply `
  --micro-typography `
  --micro-typography-profile examples\refinement\table-unified.yaml `
  --safety-level conservative
```

The profile never overrides integrity gates. On the repaired 2026-07-29 complex PDR run all 107 table operations succeeded, every table recorded one header-bold pass, package/media integrity passed, and `styled.docx` was published with `review_required`.
