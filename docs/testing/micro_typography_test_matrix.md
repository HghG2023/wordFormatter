# Micro-typography test matrix

> This is the 2026-07-28 phase-2 matrix. Its 257-page fixture references are historical. Current PDR acceptance evidence is maintained in `pdr_current_function_audit_20260729.md`.

| Area | Automated evidence |
| --- | --- |
| Grapheme clusters | combining mark, emoji ZWJ, variation selector; 200 deterministic randomized sequences |
| Script/language | Han, Latin, digits, Greek, Cyrillic, Japanese, Korean, Arabic, Hebrew, emoji |
| Protected tokens | URL, email, paths, DOI, standards, versions, models, scientific numbers, number-unit |
| Policy | strict config, profile inheritance/cycle, property-level precedence and trace |
| Context | body, heading role input, table header/body, cell address, field-protected run |
| OOXML handlers | registry/capability contract, exact replacement, run splitting/profile application, safe delete |
| Cleanup | CJK leading/trailing/internal space, punctuation adjacency, English spacing preservation, table-header preservation, consecutive blank deletion |
| Fidelity | exact/business hashes, source not overwritten, exact manifest, structural/media/relation invariants |
| Modes | apply, dry-run, audit artifacts, CLI override resolution |
| Idempotency | small real DOCX and 257-page PDR output; second run has zero intents/changes |
| Performance | repeatable generated 1,000-page DOCX, actual 257-page/8,876-paragraph document |
| Visual | Microsoft Word PDF export, 144-DPI all-page raster, pixel diff, individual changed-page review |

The phase-1 suite continues to cover package repair detection, fields, bookmarks, template authority, headers/footers, notes, images, tables, numbering, operation ordering, and enterprise end-to-end behavior. The supplied PDR production document adds 140 parts with fields, bookmarks, hyperlinks, revisions, comments, content controls, OMML, foot/endnotes, drawings, media, many sections, merged tables, and mixed page orientations.

Commands:

```powershell
python -m compileall -q src
python -m pytest -q
python -m pytest -q tests/unit/test_micro_typography_phase2.py
python -m pytest -q tests/performance/test_micro_typography_performance.py --durations=5
```
