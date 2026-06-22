# wordFormatter V1

Enterprise document structure recovery and automatic Word layout engine.

V1 turns the existing experiment pipeline into a runnable product skeleton:

- DOCX extraction through Word COM into `raw_document.json`
- rule-first structure recognition, with optional AI fallback
- repaired `DocumentTree` and executable `RenderTree` intermediate artifacts
- in-place DOCX rendering with template/fallback style application
- optional PDF export through Microsoft Word
- quality report, HTML review report, audit log, and batch summary

## Requirements

- Windows with Microsoft Word installed
- Python 3.10+
- Dependencies from `requirements.txt`

Install:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Single Document

```powershell
python main.py "C:\path\to\input.docx" --output-dir output
```

By default the structure recognizer runs offline with rules only. Enable AI explicitly:

```powershell
python main.py "C:\path\to\input.docx" --use-ai
```

AI provider configuration and API key lookup remain in `StructuralAnalysis/AiRecog/config_ai.yaml`,
`StructuralAnalysis/AiRecog/AImanger.py`, environment variables, and the local `.env` file. V1 keeps this
interface intact; the default product path does not require AI.

Skip PDF when Word PDF export is not needed:

```powershell
python main.py "C:\path\to\input.docx" --skip-pdf
```

## Batch Processing

```powershell
python main.py "C:\path\to\docx-folder" --batch --output-dir output
```

Each document gets an isolated run directory. A `batch_summary.json` is written under the output directory.

## V1 Artifacts

For each run, the engine writes:

- `extract.json`: raw document snapshot
- `recognize.json`: recognized paragraph structure
- `tree.json`: semantic `DocumentTree`
- `render.json`: executable `RenderTree`
- `render_report.json` and `render_errors.json`: Word operation results
- `styled.docx`: formatted Word output
- `pdf.pdf`: optional PDF output
- `quality_report.json` and `quality_report_html.html`: review and acceptance report
- `audit_log.json`: run metadata and error trace

Runtime outputs are ignored by Git through `output/`.

## Tree And Style Strategy

The current engine focuses on deterministic tree recovery and template-safe style application:

- repairs illegal heading jumps so the heading tree remains traversable
- represents generated list containers, list items, figures, tables, formulas, and captions explicitly
- binds captions both before and after assets, then stores bindings in `caption_library`
- attaches otherwise orphaned tables/images to the document body with audit warnings
- resolves semantic styles through configurable candidate names, for example `["标题 1", "Heading 1", "GS1"]`
- rewrites structural text for headings/captions by default, but does not rewrite normal paragraph or list text
- falls back to style-only rendering when the WordRenderer path cannot complete

Run non-COM validation:

```powershell
python -m unittest discover -s tests
```
