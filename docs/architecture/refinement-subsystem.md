# Refinement subsystem architecture

The refinement subsystem is an auditable plan-and-apply layer inside the existing semantic compiler. Its analysis path is backend-neutral; all DOCX mutation is deferred to registered operations.

```mermaid
flowchart LR
    A["Source DOCX"] --> B["NativeWordInventory"]
    C["DocumentTree + decisions"] --> D["ObjectRegistry"]
    B --> D
    D --> E["Feature plugins: analyze + plan"]
    E --> F["Dependency graph + conflict detector"]
    F --> G["DocumentRefinementPlan"]
    G --> H["RenderOperation compiler"]
    H --> I["Operation registry"]
    I --> J["Transactional OOXML apply"]
    J --> K["Field finalizer"]
    K --> L["Plan-aware quality gates"]
    L --> M["Atomic publish or block"]
```

## Contracts

`NativeWordInventory` records parts, counts, logical fields, bookmark pairs, paragraph/run/node mappings, risks, and provenance hashes. Sidecars store hashes and lengths rather than full business text.

`RefinementIntent` defines the target object, source anchors, optional half-open text span, dependency IDs, preconditions, expected effects, risk, failure policy, idempotency key, rollback group, rule ID, confidence, and reason.

`RefinementPlan` binds all intents and review items to source, tree, template, configuration, tool, rule, and environment versions. Canonical JSON ordering makes equivalent plans byte-stable.

`RenderOperation` is the execution contract. It names a registered handler and capability set; the planner never calls OOXML libraries.

## Plugin model

Each plugin implements `analyze(context) -> FeatureFindings` and `plan(context, findings) -> FeaturePlan`. Planning is deterministic and side-effect-free. The orchestrator registers object identity, heading numbering, captions, cross-references, TOC, sections, tables, images, formulae, typography, front matter, headers/footers, lists, paragraph types, notes, appendices, and bibliography plugins.

Plugins declare dependencies, capabilities, semantic style roles, generated artifacts, review items, and operations. A topological sort rejects cycles. Overlapping non-composable spans, contradictory actions, non-unique anchors, and incompatible section/table actions become conflicts or review items before execution.

## Execution and rollback

The compiler resolves all anchors against the current package, executes operations in dependency order, refreshes indices after structural edits, and checks actual effects against the plan budget. Work occurs in a transaction file. Any blocking operation or integrity failure prevents publication; the original source and prior output remain intact.

Handlers cover fields, bookmarks, numbering, sections, tables, images, paragraph formatting, metadata, and headers/footers. A legacy adapter remains for pre-v4 RenderTree operations.

## Finalization

The selector supports Microsoft Word COM, LibreOffice, update-on-open, and none. Word COM runs in a separate process with a timeout, hidden UI, bounded ownership, field/TOC refresh, repagination, save, and optional PDF export. It never kills unrelated Word processes. Backend version, capability, duration, failure, fallback, and freshness are recorded.

## Quality gates

The structural gate fingerprints business text outside approved field-result regions, table content, field and bookmark counts, relationships, media, and package validity. Additional gates validate fields/bookmarks/REF targets, page and image risks, and optional PDF visual comparison. Every gate carries the same provenance hashes as the plan.
