# Micro-typography CLI and API

## CLI flags

The existing `process` and `prepare` commands accept:

```text
--micro-typography / --no-micro-typography
--micro-typography-profile <yaml>
--cleanup-whitespace / --no-cleanup-whitespace
--cleanup-blank-paragraphs / --no-cleanup-blank-paragraphs
--safety-level conservative|standard|strict
--render-validation auto|word|libreoffice|none
--emit-language-report / --no-emit-language-report
--emit-cleanup-report / --no-emit-cleanup-report
```

`--refinement-mode dry-run` writes inventory, language, policy, cleanup, plan, and review reports without a DOCX. `audit-only` emits findings but no mutation intents. `--json` retains machine-readable workflow output.

## Standalone API

```python
import yaml
from document_engine.refinement.micro_typography.service import MicroTypographyService

profile = yaml.safe_load(open("profile.yaml", encoding="utf-8"))["micro_typography"]
result = MicroTypographyService(profile).apply(
    "already_styled.docx",
    "already_styled_refined.docx",
    report_dir="output/reports/micro_typography",
)
if result["status"] != "passed":
    raise RuntimeError(result)
```

The API never overwrites the input. Apply mode requires a distinct output path. All unknown configuration keys and unavailable operation capabilities fail deterministically.
