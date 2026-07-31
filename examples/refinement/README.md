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
