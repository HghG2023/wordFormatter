# Micro-typography profiles

Phase 2 extends `RefinementConfig` with a strict `micro_typography` section. Unknown top-level keys fail when strict mode is active.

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
| `enabled` | `false` for backward compatibility |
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

The conservative text example is [company_report_conservative.yaml](../../examples/micro_typography/company_report_conservative.yaml). The historical 2026-07-28 PDR override is [pdr_existing_typography_local_rebuild.yaml](../../examples/micro_typography/pdr_existing_typography_local_rebuild.yaml). The explicit table configuration is [table-unified.yaml](../../examples/refinement/table-unified.yaml); it mirrors the safe template-first defaults and can override them deliberately.

## Current real-document status

On 2026-07-29 the repaired formal PDR run published `styled.docx`. All 107 real `micro.apply_table_profile` operations succeeded: 92 tables used one header row and 15 used two; every table recorded exactly one header-bold pass, with zero invalid-position or failed operations. Package, media, relationship, text, and template gates passed. The older rollback results remain historical evidence in the dated reports, not current blockers.

## Version migration

Legacy phase-1 profiles load unchanged because `micro_typography.enabled` defaults to false. Enabling phase 2 activates its template-first table policy, but text cleanup and all unrelated micro-typography policies still remain disabled unless selected. Phase 2 disables the older regex-only typography writer for overlapping whitespace fixes while preserving the rest of phase 1.
