# Changelog

## Unreleased

### Added

- Enterprise DOCX refinement inventory, contracts, plan-only feature plugins, dependency/conflict validation, and deterministic plan sidecars.
- Registered OOXML operation handlers with transactional apply, expected-effect budgets, rollback metadata, and legacy compatibility.
- TOC, SEQ/REF/bookmark, heading numbering, section, table, image, formula, typography, front matter, header/footer, list, note, appendix, and bibliography planning.
- Word COM, LibreOffice, update-on-open, and none field-finalization backends with explicit freshness reporting and optional PDF export.
- Plan-aware integrity, field/reference, layout, visual-regression, and review reports.
- Apply, dry-run, and audit-only CLI modes; sample profile; architecture, ADR, migration, testing, and operations documentation.
- Double-run, native inventory, operations, finalizer, integration, and large-document performance tests.

### Compatibility

- Refinement remains disabled for legacy callers unless enabled by an explicit or template profile.
- Legacy RenderTree schemas and operations remain supported through compatibility loading and dispatch.
