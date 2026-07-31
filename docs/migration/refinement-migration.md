# Refinement migration guide

Existing API and CLI callers do not opt in automatically. An empty refinement configuration resolves to `enabled: false`, so legacy semantic formatting and artifact behavior remain available.

1. Upgrade and run the existing test suite without a refinement profile.
2. Run `audit_only` against representative documents and review `native_word_inventory.json` and the review report.
3. Run `dry_run`; approve semantic roles, TOC anchors, caption upgrades, cross-reference targets, and section policies.
4. Enable `apply` in a non-production workspace with `update_on_open` and fresh results not required.
5. Add a controlled Word COM runner when cached field results and Word pagination must be fresh.
6. Promote only when double-run convergence, structural integrity, reference validation, and performance budgets pass.

RenderTree schema v4 adds optional refinement data and richer operations. Legacy schema payloads remain loadable and old operation types are dispatched through the compatibility adapter. New producers should always emit the v4 fields.

Rollback is operationally simple: disable refinement and replay the original source/decision workspace. Refinement execution publishes atomically, so a blocked run does not overwrite the original source or a previously published target.
