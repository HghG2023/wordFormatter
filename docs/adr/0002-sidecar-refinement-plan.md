# ADR 0002: Persist refinement as a versioned sidecar plan

Status: accepted.

Refinement is stored in `document_refinement_plan.json`, not embedded as opaque mutable state in the semantic tree. The plan is bound to source, tree, template, configuration, tool, rule, and environment versions. Canonical ordering and deterministic IDs support replay, diffing, review, and cache invalidation.
