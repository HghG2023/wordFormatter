# Micro-typography profiles

`RefinementConfig` contains a strict `micro_typography` section. Unknown keys fail when strict mode is active.

## Precedence

For the normal workflow, configuration resolves as:

```text
CLI explicit value
> explicit refinement profile
> template profile
> genre/company layer
> engine safe default
```

Within a text policy, properties resolve independently:

```text
single-object override
> matching rules by priority
> location profile
> language/script/token profile
> engine preserve default
```

Later layers override only the properties they declare; every winning property retains a trace.

## Main keys

| Key | Values / default |
| --- | --- |
| `enabled` | standalone profile default: `false`; opted-in refinement default layer: `true` in conservative table-only mode |
| `mode` | `apply`, `dry_run`, `audit_only`; default `apply` |
| `safety_level` | `conservative`, `standard`, `strict`; default `conservative` |
| `preserve_business_content` | `true` |
| `require_exact_change_manifest` | `true` |
| `max_layout_iterations` | 1–3; default 2 |
| `render_validation` | `auto`, `word`, `libreoffice`, `none` |
| `language_profiles` | script/token selectors and fonts/language slots |
| `location_profiles` | part/container/semantic-role selectors |
| `cleanup` | independent blank paragraph, space, and tab policies |
| `rules` / `overrides` | deterministic selectors and object overrides |
| `table_defaults` | template-first table geometry, validated top header, one-pass bold, header-repeat, row-break, alignment, paragraph and cell-margin policy; enabled when the outer micro-typography feature is enabled |

The complete outer refinement example is [full-micro-architecture.yaml](../../examples/refinement/full-micro-architecture.yaml). The explicit conservative table configuration is [table-unified.yaml](../../examples/refinement/table-unified.yaml); it mirrors the template-first table defaults and can override them deliberately.

Generated inventories, plans, performance snapshots and validation reports belong in the run workspace under `output/`; they are not profile inputs and are not maintained in the source tree.

## Version migration

Standalone callers that provide no refinement layer resolve to `refinement.enabled: false`. Once refinement is explicitly enabled, its safe default layer activates template-first table and image handling plus conservative micro-typography planning; text cleanup and unrelated feature plugins remain disabled unless selected. Overlapping whitespace changes are owned by the micro-typography planner so that two writers do not modify the same text span.
