# Phase-2 performance report

> Historical performance baseline. It is retained for reproducibility and does not assert that the current 263-page PDR passes end-to-end.

Environment: Windows, Python 3.13 system test runtime, python-docx/lxml, deterministic single-threaded analysis.

| Workload | Result |
| --- | ---: |
| Generated 1,000-page fixture test | 2.35 s pytest call |
| PDR paragraphs analyzed | 8,876 |
| PDR visible characters | 145,334 |
| PDR language spans | 23,492 |
| PDR protected spans | 2,958 |
| PDR analysis | approximately 13.8 s |
| Final PDR analyze + plan + transaction + double native inventory + fidelity | 43.38 s |
| Final second-run idempotency verification | 44.27 s |

The analyzer is linear over paragraphs/runs/characters, does not create Word runs per character, and caches policy resolution. DOCX writes remain deterministic and serialized. The largest costs on the real file are two full package/native-inventory scans and two phase-2 analyses required by pre/post fidelity gates.
