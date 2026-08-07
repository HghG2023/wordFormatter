# Phase-2 test report

> Historical 2026-07-28 phase-2 report. Current regression is `168 passed, 1 skipped`; the real PDR run now publishes `styled.docx` with `review_required`, validated top headers, and one header-bold pass per table. See `pdr_current_function_audit_20260729.md`.

## Automated suite

- Baseline before implementation: `130 passed, 1 skipped`.
- Dedicated phase-2 unit/contract/integration/performance tests cover segmentation, scripts, tokens, policy merging, strict config, DOCX/table/field analysis, operation registry, cleanup, fidelity, dry-run, CLI, randomized graphemes, idempotency, and a generated 1,000-page document.
- Final release command: `python -m pytest -q`.
- Final result: `153 passed, 1 skipped in 23.04s`; phase 1 therefore has zero regressions.

The single skipped test is marked `windows_word` and requires a directly interactive pywin32 session. The actual deliverable nevertheless used installed Microsoft Word 16 through an approved desktop COM export script, so real-document visual validation is available and passed.

## Actual PDR validation

| Gate | Result |
| --- | --- |
| Planned exact text changes | 39 |
| Blank paragraph deletions | 0 after visual override |
| Business content hash | unchanged |
| Exact change manifest | complete |
| Fields/bookmarks/comments/revisions/SDTs/OMML | zero delta |
| Tables/sections/drawings/images/notes | zero delta |
| Media hashes / relationship targets | invariant |
| Page count | 257 -> 257 |
| Unchanged rendered pages | 247 |
| Changed rendered pages | 10, all locally inspected |
| Maximum changed-pixel ratio | 1.763224% |
| New blank/clipped/overlapping pages | none |
| Second-run intents/changes | 0 / 0 |

Two non-blocking table-header spacing findings were preserved for review instead of normalized.
