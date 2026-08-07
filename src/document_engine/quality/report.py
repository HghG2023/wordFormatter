from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any, Dict

from document_engine.utils.json_io import to_json_file


def write_quality_report(report: Dict[str, Any], json_path: str | Path, html_path: str | Path | None = None) -> None:
    to_json_file(report, json_path)
    if html_path:
        Path(html_path).parent.mkdir(parents=True, exist_ok=True)
        Path(html_path).write_text(render_quality_html(report), encoding="utf-8")


def render_quality_html(report: Dict[str, Any]) -> str:
    issues = "\n".join(
        "<tr>"
        f"<td>{escape(str(issue.get('severity')))}</td>"
        f"<td>{escape(str(issue.get('issue_id')))}</td>"
        f"<td>{escape(str(issue.get('node_id')))}</td>"
        f"<td>{escape(str(issue.get('source_ref')))}</td>"
        f"<td>{escape(str(issue.get('message')))}</td>"
        f"<td>{escape(str(issue.get('suggestion')))}</td>"
        "</tr>"
        for issue in report.get("issues", [])
    )
    metrics = "\n".join(
        f"<tr><th>{escape(str(key))}</th><td>{escape(str(value))}</td></tr>"
        for key, value in report.get("metrics", {}).items()
    )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>Quality Report</title>
  <style>
    body {{ font-family: Arial, "Microsoft YaHei", sans-serif; margin: 32px; color: #1f2937; }}
    table {{ border-collapse: collapse; width: 100%; margin: 16px 0 28px; }}
    th, td {{ border: 1px solid #d7dde5; padding: 8px; text-align: left; vertical-align: top; }}
    th {{ background: #f4f6f8; }}
  </style>
</head>
<body>
  <h1>Quality Report</h1>
  <p>Status: {escape(str(report.get("status")))}</p>
  <h2>Metrics</h2>
  <table>{metrics}</table>
  <h2>Issues</h2>
  <table><tr><th>Severity</th><th>ID</th><th>Node</th><th>Source</th><th>Message</th><th>Suggestion</th></tr>{issues}</table>
</body>
</html>"""

