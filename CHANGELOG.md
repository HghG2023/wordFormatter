# Changelog

## Unreleased

### Verified on 2026-07-29

- Added the opt-in unified table profile `examples/refinement/table-unified.yaml`, table inventory tooling, and the registered `micro.apply_table_profile` handler.
- Updated rule evidence for Chinese headings and figure/table captions without ASCII whitespace boundaries; package version now follows `pyproject.toml` (`0.3.0`).
- Full regression result: `168 passed, 1 skipped in 22.21s`.
- Fixed unknown-image metric extraction, package-directory-marker accounting, protected hyphen span mapping, package/media fingerprints, tab-stop text accounting, template style fallback, source header/footer preservation, and baseline-aware field validation.
- Audited the real PDR DOCX with 107 tables and the company DOCX template. The formal run published `styled.docx` with `review_required`; 4227 render operations succeeded with zero failures and all blocking integrity gates passed.
- Changed defaults so only table and image refinements are enabled. Table/image behavior is template-first; other enhancement plugins remain disabled unless explicitly requested.
- Added a document-wide heading hierarchy audit. AI-capable modes send only anomalous headings through a downgrade-only second pass; rules-only and external-file runs preserve the decision and emit explicit review items instead of promoting it deterministically.
- Limited automatic table headers to validated, contiguous top rows (maximum two by default) and moved header bolding into one idempotent table-level pass with a long-cell reflow guard.
- Replaced stale current-state documentation; older 2026-07-28 micro-typography reports are retained as historical evidence.

### Added

- Enterprise DOCX refinement inventory, contracts, plan-only feature plugins, dependency/conflict validation, and deterministic plan sidecars.
- Registered OOXML operation handlers with transactional apply, expected-effect budgets, rollback metadata, and legacy compatibility.
- TOC, SEQ/REF/bookmark, heading numbering, section, table, image, formula, typography, front matter, header/footer, list, note, appendix, and bibliography planning.
- Word COM, LibreOffice, update-on-open, and none field-finalization backends with explicit freshness reporting and optional PDF export.
- Plan-aware integrity, field/reference, layout, visual-regression, and review reports.
- Apply, dry-run, and audit-only CLI modes; sample profile; architecture, ADR, migration, testing, and operations documentation.
- Double-run, native inventory, operations, finalizer, integration, and large-document performance tests.

### Compatibility

- Refinement defaults enable only table and image handling; legacy callers that do not enable refinement retain their previous behavior.
- Legacy RenderTree schemas and operations remain supported through compatibility loading and dispatch.
