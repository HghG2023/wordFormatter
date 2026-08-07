# Text fidelity and cleanup safety

## Dual content fingerprints

- `exact_visible_text_hash` includes ordinary spaces, tabs, line breaks, punctuation, and paragraph order.
- `business_content_hash` excludes only U+0020, tab, and U+3000 presentation whitespace plus empty presentation-only paragraphs. It does not discard NBSP, narrow NBSP, line boundaries, numbers, units, punctuation, identifiers, or protected token content.

Every permitted text change declares exact before/after text, source and table address, grapheme-aligned offsets, reason, idempotency key, rollback group, and expected effects. A changed business hash blocks publication.

## Protected content

Automatic normalization is denied for fields/instructions, hyperlinks, revisions, content controls, formulas, drawings/text boxes, note references, complex run nodes, RTL spans, URLs, email, paths, DOI, standards, versions, models, scientific notation, and number-unit pairs. NBSP and narrow NBSP are never collapsed by the conservative rules.

## Blank paragraph policy

An empty-looking paragraph is not sufficient evidence. Deletion is denied when the paragraph is a table-cell requirement or contains section/page/column breaks, drawings, fields, bookmarks, comments, notes, revisions, content controls, OMML, hyperlinks, visual paragraph properties, or an unknown purpose.

Only an additional member of a consecutive plain body-empty run is eligible, and it must carry an XML hash plus `paragraph_delta=-1`. Execution is bottom-to-top and actual delta must match exactly. The 2026-07-28 PDR visual gate and the early 2026-07-29 table-only rollback are historical evidence. The current default disables cleanup, and the successful PDR release executed zero cleanup operations.

## Publication gates

1. All registered operations succeed transactionally.
2. Business content hash is invariant.
3. Exact changes match the manifest.
4. Planned and actual paragraph deltas match.
5. Fields, bookmarks, comments, revisions, SDTs, OMML, tables, sections, drawings, images, notes, relationships, package parts, and media hashes remain invariant unless explicitly budgeted.
6. When Word rendering is available, page count, blank pages, clipping, overlap, and changed-page regions are reviewed before publication.

The current PDR release passed all blocking gates with unchanged business text, 132/132 effective package parts, and 68/68 image relationships. Earlier 141→132 diagnostics remain evidence that no “successful formatting” claim is allowed when any gate fails.
