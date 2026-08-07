from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any, Dict, Iterable


def write_review_report(items: Iterable[Dict[str, Any]], path: str | Path, *, title: str = "WordFormatter Refinement Review") -> Path:
    values = list(items)
    rows = "\n".join(
        "<tr "
        f"data-severity='{escape(str(item.get('severity', 'review')))}' "
        f"data-rule='{escape(str(item.get('rule_id', '')))}'>"
        f"<td>{escape(str(item.get('severity', 'review')))}</td>"
        f"<td>{escape(str(item.get('code', '')))}</td>"
        f"<td>{escape(str(item.get('plugin', '')))}</td>"
        f"<td>{escape(', '.join(str(value) for value in item.get('source_ids', [])))}</td>"
        f"<td>{escape(str(item.get('target_object_id', '')))}</td>"
        f"<td>{escape(str(item.get('message', '')))}</td>"
        "</tr>"
        for item in values
    )
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{escape(title)}</title>
<style>body{{font-family:Arial,"Microsoft YaHei",sans-serif;margin:28px;color:#172033}}table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #ccd3df;padding:8px;vertical-align:top}}th{{background:#eef2f7}}.controls{{margin:12px 0}}select{{padding:6px}}</style></head>
<body><h1>{escape(title)}</h1><p>Review items: {len(values)}</p>
<div class="controls"><label>Severity <select id="severity"><option value="">all</option><option>error</option><option>warning</option><option>review</option><option>info</option></select></label></div>
<table><thead><tr><th>Severity</th><th>Code</th><th>Plugin</th><th>Source</th><th>Object</th><th>Message</th></tr></thead><tbody>{rows}</tbody></table>
<script>document.getElementById('severity').addEventListener('change',e=>{{document.querySelectorAll('tbody tr').forEach(r=>r.hidden=!!e.target.value&&r.dataset.severity!==e.target.value)}})</script>
</body></html>""",
        encoding="utf-8",
    )
    return target
