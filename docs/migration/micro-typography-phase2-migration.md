# Phase-2 migration

## Compatibility

- Existing refinement profiles remain valid.
- Phase 2 is disabled by default, so phase-1 output is unchanged until explicitly enabled.
- Existing `document-refinement-plan-v1`, `SourceReference`, and operation registry paths remain authoritative.
- Ten new sidecars are added to workspaces. Disabled runs emit deterministic `status=disabled` placeholders so prior artifact iteration remains valid.
- `RefinementContext.source_path` is additive and defaults to an empty string for existing direct constructors.

## Enabling

Use a profile:

```powershell
wordformatter process --input input.docx --output run --micro-typography-profile examples/micro_typography/company_report_conservative.yaml
```

Or enable selected CLI behavior:

```powershell
wordformatter process --input input.docx --output run --micro-typography --cleanup-whitespace --cleanup-blank-paragraphs --safety-level conservative
```

For an already formatted file, use `MicroTypographyService` so the phase-1 base styling pass is not repeated.

## Rollback

The source is never overwritten. Reject the generated output and retain the original; the execution report identifies the single `rg:micro_typography` rollback group. A failed content, structure, cleanup, or visual gate does not publish its transaction file.
