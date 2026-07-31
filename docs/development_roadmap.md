# Development Roadmap

## Now

- Runnable DOCX fallback pipeline.
- Serializable RawDocument, DocumentTree, RenderTree.
- Rule recognition and basic quality reports.
- CLI and batch entry points.

## Next

- Preserve true mixed body order for DOCX paragraphs, tables, images, formulas, and fields.
- Add OOXML executors for table header repeat, TOC, REF, SEQ, PAGEREF, headers, and footers.
- Add a mainline high-fidelity renderer under `src/document_engine/renderer` if Word COM support is required.
- Add template DOCX style validation.

## Later

- PDF layout extraction.
- OCR review center.
- Large-document performance benchmark.
- Multi-template switching acceptance tests.
- Web review center and manual correction persistence.
