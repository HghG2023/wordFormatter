# Implementation Plan

## Phase 1: Runnable Core

Status: completed in this pass.

- Add `src/document_engine` package with clear module boundaries.
- Implement RawDocument, Recognition, DocumentTree, RenderTree schemas.
- Add JSON serialization for core intermediates.
- Add `python-docx` DOCX input and output fallback.
- Add CLI command:

```powershell
python -m document_engine.cli.main process --input path\to\input.docx --template examples/templates/default/template_profile.json --output output --mode inplace
```

## Phase 2: Fidelity Upgrade

Status: next.

- Preserve true DOCX body order across paragraphs, tables, images, formulas, section breaks, fields, bookmarks, headers, and footers.
- Add OOXML operation executor for repeat table header, TOC, REF, SEQ, PAGEREF, header, footer, and section breaks.
- Add high-fidelity renderer backends under `src/document_engine/renderer` with safe process cleanup when external engines are used.

## Phase 3: Template Center

Status: partial.

- Current profile loader supports `template_profile.json` and split JSON files.
- Next: read actual `template.docx` styles and validate style existence before rendering.
- Next: support at least three templates for the same `tree.json`.

## Phase 4: Review And Quality

Status: partial.

- Current quality report detects schema issues, missing styles, missing captions, low confidence recognition, failed operations, and unsupported operations.
- Next: add numbering continuity checks, invalid cross-reference detection, TOC presence, page header/footer policy, image overflow, and table overflow checks.

## Phase 5: Batch And Recovery

Status: initial.

- Current batch processor isolates each document and writes `batch_summary.json`.
- Next: add resumable stage execution, retry policy, per-stage timing, memory baseline, and failure recovery.
