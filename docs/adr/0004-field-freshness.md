# ADR 0004: Model field freshness explicitly

Status: accepted.

`fresh`, `stale_requires_open`, `skipped`, and `failed` are distinct outcomes. Word COM and LibreOffice can produce refreshed results; update-on-open only writes an OOXML request. A workflow that requires fresh results blocks unless the selected backend guarantees them.
