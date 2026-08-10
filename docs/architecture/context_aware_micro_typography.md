# Context-aware micro-typography architecture

## Runtime flow

```text
immutable DOCX source
  -> native/source inventory
  -> ContextPath + grapheme/run map
  -> script/language/token/protection analysis
  -> per-property profile resolution and trace
  -> cleanup findings (safe vs review)
  -> exact MicroTypographyPlan
  -> existing RefinementIntent / operation registry
  -> transaction DOCX
  -> text + structure + cleanup gates
  -> optional Word render convergence gate
  -> atomic publication
```

The normal enterprise workflow loads `MicroTypographyPlugin` through `default_plugins()`. The standalone `MicroTypographyService` uses the same analyzer, planner, registered handlers, `SourceLocator`, and quality gates when an already styled document should receive only micro-typography processing.

## Contracts

- `ContextPath` identifies part, story, section, container, semantic role, object, paragraph, runs, logical relation, and optional rendered position.
- `LanguageSpan` is aligned to Unicode grapheme boundaries and records script, resolved language, token type, and protection reasons.
- `ResolvedTextPolicy` is a property-level merge. Every property carries its own resolution trace and the result has a deterministic policy hash.
- `CleanupFinding` distinguishes detection from permission to mutate.
- `MicroTypographyPlan` contains deterministic intents, exact before/after manifest entries, policy hashes, rollback group, dependencies, and declared paragraph delta.

## Segmentation and protection

Production segmentation uses `regex` `\X`; the bounded fallback preserves combining marks, variation selectors, emoji modifiers, and ZWJ sequences. The script registry covers Han, Latin, Common/Inherited, digits, Greek, Cyrillic, Hiragana, Katakana, Hangul, Arabic, Hebrew, emoji, and unknown fallback.

Token detection is ordered and overlap-aware for URLs, email, Windows/Linux paths, DOI, standards, versions, model identifiers, scientific notation, number-unit pairs, dates, numbers, and Latin words. Structural protection incorporates fields, hyperlinks, bookmarks/comments where detectable, revisions, SDTs, drawings, OMML, text boxes, breaks, and note references. RTL spans default to preserve-only.

## Planning and execution

- Character profiles are emitted only for unprotected grapheme spans with non-empty resolved properties.
- Formatting handlers split only plain text runs at exact boundaries, clone existing run properties, and change only requested `rPr` slots.
- Exact text cleanup runs right-to-left per paragraph to prevent offset drift.
- Body empty-paragraph deletion runs bottom-to-top to keep source identities stable.
- Table-cell targets retain their body-level table source reference plus `{row, column, paragraph}` address.
- Overlap conflict keys include the table address, preventing unrelated cells from being treated as the same writer.

## Complexity

Paragraph analysis is approximately O(characters + runs + token matches). Policy results are cached by context/span/config key. Writes are deterministic and single-threaded. Performance must be measured with the scripts under `tests/performance/` for the target document and environment; no fixed machine-specific timing is part of this architecture contract.
