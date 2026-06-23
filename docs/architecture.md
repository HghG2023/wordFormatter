# Architecture

The engine follows the project target pipeline:

```text
Input Adapter
-> RawDocument
-> Structure Recognition
-> DocumentTree
-> Template Profile Center
-> Numbering / Caption / Reference / Layout
-> RenderTree
-> Word Renderer
-> Reports
```

## Core Layers

- `raw`: original facts extracted from DOCX/TXT/Markdown/PDF/OCR.
- `recognition`: candidate structure labels with confidence and detector metadata.
- `tree`: semantic structure facts independent of Word rendering.
- `template`: configurable style, numbering, layout, TOC, header/footer, and validation profile.
- `render_tree`: execution plan derived from `DocumentTree` and template profile.
- `renderer`: backend executors for in-place and rebuild DOCX output.
- `quality`: acceptance and review reports.

`src/document_engine` is the only mainline implementation. New product code should extend these packages and must not call the historical root-level pipeline or old processing directories.

## Current Backends

- DOCX input: `python-docx` fallback.
- DOCX output: in-place copy plus supported paragraph/table operations, or rebuild mode.
- PDF output: interface reserved.
- Word COM: not part of the mainline backend. A future high-fidelity backend must be implemented under `src/document_engine/renderer`.
