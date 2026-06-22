# Usage

## Install

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install -e .[dev]
```

## Process One DOCX

```powershell
python -m document_engine.cli.main process `
  --input examples/input/demo.docx `
  --output output `
  --mode inplace
```

默认使用 `AI + 规则` 识别。AI 不可用时任务失败。显式纯规则模式：

```powershell
python -m document_engine.cli.main process `
  --input examples/input/demo.docx `
  --output output `
  --mode inplace `
  --recognition-mode rules
```

未传 `--template` 时固定使用 `FormatProcess/tamplates` 模板包。

输出目录格式：

```text
<output_root>/<input_stem>_<YYYYMMDD_HHMMSS>/
```

Outputs:

- `raw_document.json`
- `recognize.json`
- `tree.json`
- `render.json`
- `render_report.json`
- `quality_report.json`
- `quality_report.html`
- `audit_log.json`
- `styled.docx`

## Batch

```powershell
python -m document_engine.cli.main process `
  --input examples/input `
  --output output `
  --mode inplace `
  --batch `
  --recognition-mode rules
```

## Tests

```powershell
pytest
```
