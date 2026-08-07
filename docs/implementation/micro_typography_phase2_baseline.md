# Phase 2 baseline audit

> Historical phase-2 baseline from 2026-07-28. Its 257-page render describes an earlier candidate, not the 263-page 2026-07-29 PDR run. Current evidence is in `docs/testing/pdr_current_function_audit_20260729.md`.

## Starting point

- Branch base: phase-1 commit `1cecf5efff1c14487b5732017504f84a14e569f0`.
- Phase-1 regression command: `python -m pytest -q`.
- Result before phase-2 changes: `130 passed, 1 skipped` in 18.79 seconds.
- The skipped test requires an interactive Microsoft Word session; Word 16 was subsequently used for the real-document visual gate.
- No project-owned formatter, static type checker, or linter was configured. `python -m compileall -q src` is therefore retained as the import/syntax gate.
- Pre-existing untracked `docs/project_flow/` content was treated as user-owned and left unmodified.

## Existing architecture retained

The phase-1 path already provided immutable `RefinementContext`, plan-only plugins, deterministic intents, a single operation registry, in-place DOCX transactions, structural integrity checks, field finalization, and review artifacts. Phase 2 extends these contracts; it does not introduce a competing renderer or publishing path.

## Real-document baseline

Input: `PDR评审前卫星软件专项审查_排版完成.docx`.

| Fact | Baseline |
| --- | ---: |
| File size | 5,809,969 bytes |
| Word pages | 257 |
| Body paragraphs | 1,647 |
| Tables | 107 |
| Sections | 39 |
| Inline shapes | 32 |
| Package parts | 140 |
| Native paragraph maps | 9,754 |
| Fields / bookmarks | 242 / 400 |
| Hyperlinks / revisions / comments | 58 / 27 / 3 |
| Content controls / OMML | 3 / 4 |
| Images / drawings | 79 / 65 |

All 257 original pages were rasterized from Microsoft Word at 144 DPI and inspected before modification. Existing blank pages 68, 96, and 147 were classified as layout/section facts to preserve unless a later visual gate proved otherwise.

## Baseline risks addressed

1. Phase-1 typography used regular-expression matches without Unicode grapheme semantics.
2. Table-cell text had no stable paragraph address behind a body-level table `SourceReference`.
3. Multiple exact replacements needed an explicit right-to-left dependency chain.
4. The orchestrator rewrote intent IDs without remapping plugin-local dependencies.
5. Blank paragraph safety and exact/business dual hashes were not first-class contracts.
6. Reports did not expose per-property policy resolution traces.

These items are resolved by the phase-2 implementation described in the architecture and safety documents.
