# wordFormatter V1

Enterprise document structure recovery and automatic Word layout engine.

V1 turns the existing experiment pipeline into a runnable product skeleton:

- DOCX extraction through Word COM into `raw_document.json`
- rule-first structure recognition, with optional AI fallback
- `DocumentTree` and `RenderTree` intermediate artifacts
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
