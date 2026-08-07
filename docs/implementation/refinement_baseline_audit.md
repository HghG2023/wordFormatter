# Refinement baseline audit

> Historical record for commit `5361cbd` on 2026-07-28. Do not use its test counts or platform findings as current status; see `docs/testing/pdr_current_function_audit_20260729.md`.

Audit date: 2026-07-28. Baseline commit: `5361cbd03ee1b9ff014acedb03da22c933de906b`.

## Verified baseline

- The repository already provided a replayable `prepare -> decision -> compile` workflow, stable `source_id` references, DocumentTree/RenderTree contracts, template style binding, in-place DOCX rendering, audit artifacts, and content-integrity checks.
- The pre-change test baseline was 91 passing tests in 16.11 seconds on Windows/Python 3.11.
- Existing native capability was limited to package inventory and source anchors. It did not model logical Word fields, nested fields, bookmark pairs, safe run spans, or high-risk OOXML structures as one reusable inventory.
- Render operations were selected by a conditional executor. There was no capability registry, dependency-aware transaction, expected-effect budget, or explicit rollback group.
- Field freshness had no auditable backend abstraction. Word COM, LibreOffice, and update-on-open behavior were not distinguished.
- Content integrity assumed most text and package structure were invariant. It could not distinguish approved generated field text from unplanned business-text changes.

## Reuse decisions

| Existing component | Decision | Reason |
|---|---|---|
| `workflow.prepare` / `workflow.compile` | Extend | Preserves replayability and artifact ownership. |
| `SourceReference` and `source_id` | Extend | Stable source identity remains the primary anchor. |
| DocumentTree / RenderTree | Reuse with schema extension | Keeps analysis backend-neutral; operations remain serializable. |
| Template profile and style bindings | Extend | Refinement declares semantic roles instead of hard-coded style names. |
| In-place compiler | Refactor into transaction executor | Maintains source object fidelity and atomic publication. |
| Existing quality checker | Compose with new gates | Retains compatibility while adding plan-aware integrity. |

## Gaps addressed

The implementation adds a native OOXML inventory, immutable plan contracts, plan-only feature plugins, deterministic dependencies and conflict detection, an operation registry, source-span aware handlers, isolated field finalizers, plan-aware structural integrity, field/layout/visual reports, dry-run/audit-only modes, review artifacts, performance fixtures, and Windows Word acceptance tooling.

## Compatibility risks identified before implementation

- Extending RenderTree without a legacy loader would strand saved v3 artifacts; the v4 fields therefore have defaults and old operations remain executable.
- Importing template section properties after refinement could erase generated page-numbering and landscape semantics; the package importer therefore merges template authority while preserving plan-owned section properties.
- A stricter visible-text hash would reject legitimate cached field-result changes; the refinement gate therefore separates semantic business text, generated field results, tables, media, and relationships.
- COM automation inside the compiler process could hang a batch worker or retain Word processes; the Word backend therefore runs in an isolated subprocess with a timeout and an explicit freshness result.
- A full native scan when refinement is disabled would regress the established path; disabled jobs retain a lightweight compatibility sidecar and lazy-load the refinement implementation.

## Planned file mapping

| Existing area | Planned change |
|---|---|
| `workflow/prepare.py` | Create the native inventory, risk facts, hashes, and replayable sidecars. |
| `workflow/compile.py` | Insert planning, operation compilation, transactional execution, finalization, quality gates, and atomic publication. |
| `render_tree/schema.py` / `validator.py` | Add v4 dependency, anchor, span, effects, idempotency, rollback, and compatibility semantics. |
| `renderer/operation_executor.py` | Preserve legacy handlers while dispatching refinement operations through a capability registry. |
| `renderer/source_locator.py` | Resolve paragraphs, run spans, fields, bookmarks, sections, headers/footers, and generated objects with cache validation. |
| `renderer/docx_inplace_compiler.py` | Execute dependency-ordered rollback groups on a temporary copy and validate effect budgets. |
| `template/style_binding_resolver.py` / `template_package_importer.py` | Merge plan-required semantic roles and preserve plan-owned section semantics. |
| `quality/` | Add plan-aware structural, field, layout, image-DPI, PDF, visual, and review reporting. |
| `refinement/` | Add contracts, configuration, context, inventory, object identity, plugins, DAG, conflict policy, orchestration, and plan compiler. |
| CLI and examples | Add non-interactive refinement modes, backend selection, freshness/PDF switches, profiles, and review output. |

## Deliberate boundaries

- The analyzer and planner do not mutate DOCX files.
- Rebuilding an entire document, replacing arbitrary floating objects, executing macros, and silently repairing ambiguous or broken native fields are outside the automatic path.
- LibreOffice freshness is reported as fresh for its own rendering engine, but its pagination is never claimed to be identical to Microsoft Word.
- Update-on-open is always reported as `stale_requires_open`; it is never presented as a completed refresh.
