# Current Code Audit

## EnterpriseProductVersion Scope

This branch extracts the enterprise product mainline and removes the historical compatibility implementation. The only product code path is `src/document_engine`, with CLI access through:

```powershell
python -m document_engine.cli.main
```

## Active Project Structure

- `src/document_engine/`: mainline package for input adapters, RawDocument, recognition, DocumentTree, template loading, numbering, caption/reference/layout, RenderTree, renderers, quality reports, batch processing, and CLI.
- `examples/`: mainline sample input and default template profile.
- `templates/`: render profile examples.
- `tests/`: pytest unit and integration tests for the mainline package.
- `docs/`: architecture, usage, template, roadmap, and audit documents.

## Mainline Decisions

- Default template source is `examples/templates/default/template_profile.json`.
- DOCX template bundles must contain `template.docx` and `template_profile.json`.
- Default recognition mode is `rules`.
- AI recognition remains an explicit extension point under `src/document_engine`; no historical AI module is imported.
- Style copying uses the mainline `python-docx` style XML backend.
- Historical root-level entry points and compatibility directories are removed from this branch.

## Remaining Product Gaps

- DOCX mixed object ordering still needs stronger extraction for complex Word documents.
- Word fields, TOC, headers, footers, references, and advanced table/image operations are still reported as unsupported or future backend work.
- A future high-fidelity renderer must be implemented inside `src/document_engine/renderer`.
- Larger fixtures and performance baselines are still needed for enterprise acceptance.
