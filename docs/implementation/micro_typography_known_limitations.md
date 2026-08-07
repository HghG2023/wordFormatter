# Conservative limitations and fallbacks

1. Natural-language detection is script/profile based, not a statistical sentence-language model. Ambiguous Common/Inherited spans fall back safely.
2. Arabic/Hebrew and other bidi text are segmented and reported but preserved by default; the engine does not reorder bidi spans.
3. Text boxes, SmartArt, OLE, complex DrawingML, revision bodies, complex hyperlinks, and OMML are inventory/review targets, not automatic cleanup targets.
4. Header/footer/footnote/endnote text remains audit-only unless a profile explicitly enables a tested subtype.
5. `regex` provides full Unicode `\X`; the no-dependency fallback is intentionally bounded and conservative.
6. Automatic blank-paragraph deletion proves structural eligibility, not aesthetic intent. A reliable Word/LibreOffice visual gate is still required for publication when deletion is enabled.
7. Table-header internal spaces remain preserved by the conservative default. Automatic headers are limited to validated contiguous top rows (two maximum by default), and bolding runs once per table with a long-cell guard. Publication still requires package integrity and visual proof; the repaired 2026-07-29 PDR run passed both.
8. The repository has no configured static type checker or linter; compile/import and pytest gates are authoritative for this release.
9. Pixel comparison reports rendering differences; it does not claim semantic improvement. Every changed page must still be inspected.
10. `python-docx` may not decode dimensions for every embedded image type and may omit unknown package parts when saving a complex document. The current implementation treats unknown image dimensions conservatively and restores/verifies package parts; the gate must remain enabled for other documents.
11. Multiple character operations on one paragraph can invalidate later visible-text span preconditions. Operations are now ordered and mapped against protected visible spans; any new mismatch remains a blocking rollback condition.
