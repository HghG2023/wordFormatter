# Refinement configuration

Configuration precedence is: explicit CLI/profile values, template profile, document-genre rules, company rules, then engine defaults. Existing callers remain compatible: refinement is disabled when no layer opts in.

Use `--refinement-profile examples/refinement/company-report.yaml` or set `template_profile.refinement`. In strict mode, unknown keys are rejected.

## Top-level controls

| Key | Values | Meaning |
|---|---|---|
| `enabled` | boolean | Enables inventory, planning, execution, finalization, and refinement gates. |
| `mode` | `apply`, `dry_run`, `audit_only` | Apply changes, emit a plan only, or inventory/audit without output. |
| `strict` | boolean | Converts unsafe or ambiguous conditions into blockers where specified. |
| `fail_on_unplanned_change` | boolean | Blocks publication when observed effects exceed the plan. |
| `retain_failure_snapshot` | boolean | Retains a hidden partial DOCX snapshot after a blocked transaction for controlled diagnostics. |

Feature sections are `heading_numbering`, `caption`, `cross_reference`, `toc`, `section`, `table`, `image`, `formula`, `typography`, `micro_typography`, `front_matter`, `header_footer`, `list_formatting`, `paragraph_types`, `footnote_endnote`, `appendix`, `bibliography`, and `technical_content`. Every section has an `enabled` flag and feature-specific policy. `style_fallbacks` is a shared style-definition layer rather than an executable plugin.

The engine default layer remains inactive until a caller, template, genre, or company layer opts into refinement. Once opted in, the default enabled set is `table`, `image`, and the conservative `micro_typography` layer. The micro layer is table-only by default: it does not enable character profiles, text cleanup, tab/space rewriting, or blank-paragraph deletion. Macro table/section operations are dependency predecessors of micro operations; within the micro layer, table profiles precede character spans, exact text replacements follow formatting, and safe paragraph deletion runs last.

`native_inventory` controls header/footer and footnote/endnote scanning and broken nested-field rejection. `field_update` selects `auto`, `word_com`, `libreoffice`, `update_on_open`, or `none`, plus fallback, freshness requirement, timeout, and PDF export. A profile that can select Word COM is limited to 180 seconds. `quality` selects broken-reference, duplicate-bookmark, field-error, package-damage, PDF, and visual-regression gates.

## Authority and execution order

The implementation keeps macro layout and micro refinement under separate ownership:

1. the template catalog and semantic style bindings resolve document title, heading levels, body, and any template-owned specialized styles;
2. macro operations register heading/body structure and template styles;
3. refinement plugins register micro operations and explicit section/page policies;
4. the conflict detector, dependency graph, capability check, and declared-effect validator test the complete execution plan;
5. the compiler imports the template package first, materializes only missing configured fallback styles, then executes the approved operations;
6. field, package, business-text, relationship, media, and optional visual audits run before publication.

This ordering means a micro operation cannot silently overwrite a template-owned title, heading, or body style. A specialized fallback is used only when its exact semantic role is absent from the template. The output plan records whether a binding came from the template or `configured_fallback`.

## Detailed configuration domains

| Domain | Template authority | Configured fallback or policy |
|---|---|---|
| Heading numbering | Reuses numbering inherited by the bound template heading style | `heading_numbering.fallback.levels.1..9` defines `number_format`, `level_text`, suffix, indentation, tabs, start and restart behavior |
| TOC | Native TOC field and exact template TOC styles | `toc.level_style_roles` binds levels 1..9; `style_fallbacks.styles.toc.level_N` defines font, size, indentation, right tab and leader; `show_page_numbers` controls page-number output; `page_break_before` starts a generated TOC on a fresh front-matter page |
| Captions | Caption style for each semantic caption role | `caption.profiles.figure/table/formula` defines label, sequence, simple/chapter mode, separator, chapter level, number format, position, and style role; label text changes only when `rewrite_label: true`, while unsafe position mismatches remain review items |
| Cross references | Existing valid fields are preserved | Uniquely resolved manual numbers become native `REF`; configured page references become `PAGEREF`; ambiguous or protected spans are preserved/reviewed |
| Tables | Existing table style and widths are preserved by default | Named presets select borders (`preserve`, `grid`, `three_line`, `none`), alignment, fonts, header validation/repeat, cell margins, spacing and row-break policy |
| Images | Media bytes, relationships, floating placement and aspect ratio remain authoritative | Named presets define max width, paragraph alignment/spacing and keep-with-next; `paragraph_height_policy: release_exact_for_inline` releases only an inline image's clipping exact line height, while floating images are preserved for review; effective DPI is audited |
| Sections/pages | Existing section definitions are the source baseline | `section.page_setup`, anchored `section.breaks`, and `section.page_numbering` define paper, orientation, margins, text area, columns and deterministic cover/front-matter/body numbering; `toc.insertion_anchor: body_start` reuses `section.body_start_anchor` |
| Header/footer | Template package parts are imported before refinement | First/even/default header/footer patterns, odd/even and first-page flags, link-to-previous policy, stable role-based or legacy index overrides, and native page fields (`{PAGE}`, `{NUMPAGES}`, `{SECTIONPAGES}`, `{STYLEREF:Heading 1}`); cover suppression removes only page-number fields |
| Reusable pages | Template styles referenced by the component must exist in the target | `front_matter.components` imports a DOCX body at document start or an exact before/after anchor; unsafe relations, private numbering, macros, signatures and bookmark collisions block import |
| Lists/appendices | Template-owned list and appendix styles/numbering are reused first | Native numbering fallback, appendix heading style and alpha numbering; semantic recognition keeps list items distinct from headings |
| Formula/code/units/symbols | Native OMML, field instructions and source text are preserved | Formula alignment/style, code-block fallback style, and span-scoped unit/symbol font slots; normalization is off by default; `formula.hide_legacy_mathtype_control_fields` hides only the presentation runs of an exact legacy `MACROBUTTON MTEditEquationSection2` control so Word cannot copy its button label into a generated TOC, while retaining the field instruction, nested `SEQ` fields and OMML content |
| Notes/bibliography/paragraph types | Exact template semantic styles | Dedicated fallbacks for notes, bibliography, appendix, formulas, captions and code; generic macro body style is never replaced globally |

The complete reference profile is `examples/refinement/full-micro-architecture.yaml`. It is deliberately an overlay: omitted level definitions and fallback style identity fields come from validated engine defaults, so a project can override just the properties it owns. The resolved profile selects every registered feature section. The legacy phase-1 `typography` plugin remains selected for capability/audit completeness, but when `micro_typography` is enabled it records that the exact-span phase-2 engine is the single writer. Destructive whitespace normalization and paragraph deletion remain off intentionally; “all features selected” does not grant permission to rewrite business text.

### Fallback style schema

Each `style_fallbacks.styles.<semantic_role>` entry has an exact `style_id`, `style_name`, and `style_type`, plus optional `based_on`, `font`, and `paragraph` objects. Font properties include Word font slots (`ascii`, `hAnsi`, `eastAsia`, `cs`), size, bold, and italic. Paragraph properties include alignment, left/right/first-line indent, spacing, line spacing, pagination flags, and a right-aligned tab stop with leader. Defaults include Heading 5/6, the figure container, the normal table style, TOC levels 1–9, TOC heading, figure/table/formula captions, formula, code, appendix, bibliography, footnote, and endnote styles. `table.normal` only supplies the table-style identity and base style; table borders, width, cell margins, and header behavior remain owned by the selected table preset.

Template validation treats document title, Heading 1–4, normal body, figure caption, and table caption as hard template roles: fallbacks cannot satisfy them. For every other requested role, a fallback proves coverage only when refinement and `style_fallbacks` are enabled, the fallback passes schema and base-style/type resolution, and the feature that introduces a dynamic role is enabled. A missing optional template role may therefore be covered; an explicit bad or ambiguous template mapping is still an error. Use `validate-template --refinement-profile <yaml-or-json>` to obtain the per-role coverage source before a run. This preflight classification does not relax strict Apply-time binding.

### Reusable preset schema

`table.presets` and `image.presets` accept additional project-defined names. Selecting a custom table preset materializes it into the resolved `micro_typography.table_defaults` profile, while an explicitly supplied micro table property still has the highest precedence. Built-in table presets are `company`, `academic`, and `three_line`; built-in image presets are `document`, `company`, and `academic`.

## CLI examples

```powershell
python -m document_engine.cli.main process `
  --input input.docx `
  --template examples/enterprise/template_package `
  --template-type docx-bundle `
  --output output `
  --recognition-mode rules-only `
  --provider rule-only `
  --refinement-profile examples/refinement/company-report.yaml `
  --refinement-mode dry-run
```

For a headless environment, set `field_update.backend: update_on_open` and `require_fresh_results: false`. For a controlled Windows delivery runner, use `word_com`, `fallback: none`, `require_fresh_results: true`, and a timeout no greater than 180 seconds. Apply writes pre-Word and post-Word integrity reports separately: the first enforces the plan's change budget; the second tolerates Word's field caches, relationship IDs and media-name normalization while still blocking business-text, media-content, field-instruction or section-semantic loss. `workflow_events.jsonl` is the redacted stage/operation timeline and `failure_report.json` preserves the original exception chain on failure.

For a cover, revision page and generated TOC, derive document-specific anchors after a dry-run and use the structured region policy below. `body_start_anchor` must resolve uniquely in strict mode; a literal placeholder must never be used for Apply.

```yaml
toc:
  insertion_anchor: body_start
  page_break_before: true
front_matter:
  components:
    - {component_id: cover, section_role: cover, source_docx: cover.docx, position: document_start, allow_sections: false}
    - {component_id: revision, section_role: front_matter, source_docx: revision.docx, position: before, anchor: src_000123, allow_sections: false}
section:
  body_start_anchor: src_000123
  page_numbering:
    enabled: true
    cover: {component_id: cover, visible: false}
    front_matter: {format: lowerRoman, start: 1, visible: true}
    body: {format: decimal, start: 1, visible: true}
header_footer:
  section_overrides:
    - {role: cover, link_to_previous: false, suppress_page_fields: true}
    - {role: front_matter, link_to_previous: false}
    - {role: body, link_to_previous: false}
```

The cover/front-matter and front-matter/body section properties are attached to the existing boundary paragraphs instead of being emitted as standalone blank section-break paragraphs. This prevents a full-page component or an expanded TOC from turning the break marker itself into a visible blank page. If either boundary cannot be represented by an unambiguous body-level paragraph, strict execution blocks instead of guessing.

## Unified table preset

`examples/refinement/table-unified.yaml` is the explicit document-wide table profile. The safe engine default uses the same template-first table policy whenever refinement is enabled; legacy callers with refinement disabled remain unchanged. It applies without rebuilding table structure or column widths. The profile provides:

- automatic one- or two-level header detection restricted to contiguous rows at the top, one table-level bold pass, and repeating header rows;
- template-owned fonts and font size by default (`fonts: {}` and `font_size_pt: null`); explicit profiles may override them;
- zero left, right, first-line, and hanging indentation in every cell paragraph;
- horizontal and vertical centering, single line spacing, zero paragraph spacing, consistent cell margins, and wrapping;
- exact-manifest cleanup of cell-edge spaces, redundant interior spaces, tabs, manual line breaks, and redundant empty cell paragraphs;
- a keep-row-together pagination policy by default, with optional `auto` and `allow` modes for unusually tall data rows.

Set `table_defaults.header_rows` to a positive integer when automatic detection is not appropriate. `header_position` defaults to `top`, `max_header_rows` defaults to 2, and `header.max_cell_characters` defaults to 48 so an implausibly long header cannot trigger disruptive bold reflow. `style_name` may be omitted to preserve each table's current Word table style. The standalone micro profile still defaults its outer switch to off, while the opted-in refinement default layer enables it in conservative table-only mode. Cleanup, language rewrites, blank-paragraph deletion, and unrelated enhancements remain off unless explicitly configured.
