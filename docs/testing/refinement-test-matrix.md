# Refinement test matrix

## Fixture and assertion matrix

| Fixture or generator | Scenarios represented | Structural assertions | Safety/idempotency assertions |
|---|---|---|---|
| Native inventory builders | simple, complex, nested, and broken fields; bookmarks; headers/footers; notes; risks | logical field instances, normalized instructions, begin/separate/end pairing, run/node slices, bookmark ranges | broken structures are isolated and protected spans are not rewritten |
| OOXML handler fixtures | SEQ, REF/PAGEREF instruction, TOC, bookmarks, multilevel/appendix numbering, page fields, sections, tables, images, metadata, notes | package reopens; relationships and part XML remain valid; target capabilities exist | idempotency keys reuse existing structures; actual effects stay inside the declared budget |
| Enterprise DOCX example | headings, captions, references, table, image, template styles, front/body sections | plan, render operations, fields, bookmarks, page numbering, style binding, integrity reports | dry-run/audit-only do not publish; ambiguous references remain literal and produce review items |
| Generated duplicate-caption fixture | two targets with the same displayed number | no REF is emitted for the ambiguous target | original reference text is byte-for-byte preserved |
| Double-run workflow fixture | generated TOC, SEQ/REF/bookmarks/numbering/sections | second package has the same normalized business structure | second run creates no duplicate structural objects |
| Protected/macro/damaged package fixtures | protection, signatures/macros, malformed fields, risky node boundaries | blockers and risk flags are serialized | automatic writes are blocked or downgraded to review |
| 1,000-page-block benchmark | 2,108,831 visible characters and 2,251 planned operations | output reopens and content-integrity gate passes | records stage timings, failed operation count, and peak Python memory |

## Platform and backend matrix

| Platform/backend | Automated coverage | Required acceptance evidence | Known environment difference |
|---|---|---|---|
| Cross-platform pure OOXML | normal unit/contract/integration suite | all package, plan, operation, and safety assertions pass | ZIP metadata may vary; canonical fingerprints ignore volatile values |
| Windows + update-on-open | normal suite and CLI smoke tests | status is `stale_requires_open`; required freshness blocks publication | update-on-open never claims a completed refresh |
| Windows + Microsoft Word COM | `windows_word` opt-in test and `scripts/test-word-com.ps1` | isolated Word instance updates fields, repaginates, saves, optionally exports PDF, and reports `fresh` | requires an interactive licensed Office desktop session |
| LibreOffice | mocked selector/finalizer tests plus opt-in executable run | subprocess exits cleanly, output reopens, freshness is attributed to LibreOffice | pagination is not asserted pixel-identical to Word |
| PDF/visual | enabled only with an available renderer | page count/bounds checks, risk thumbnails, and same-engine tolerant diff | baselines are keyed by renderer/version/font environment |

Run the normal suite with `python -m pytest -q`. Run coverage with `python -m pytest -q --cov=src/document_engine --cov-branch --cov-report=term`. Run the large benchmark with `python tests/performance/benchmark_refinement_pipeline.py --pages 1000 --target-chars 2097152 --output docs/refinement_performance_baseline.json`.

The real Microsoft Word smoke test is intentionally opt-in because it opens an isolated COM instance and requires an interactive Office installation. Run `scripts/test-word-com.ps1`; the test exports a PDF and asserts fresh fields. CI should use a dedicated Windows runner with no unattended Word dialogs, a fixed Office update channel, and enough desktop-session permissions for COM automation.
