from __future__ import annotations

import re
from typing import Any, Dict

from docx.oxml import OxmlElement

from document_engine.renderer.source_locator import SourceLocator

from .base import execute_safely
from .field_ops import _field_runs


_TOKEN = re.compile(r"\{(PAGE|NUMPAGES|SECTIONPAGES|STYLEREF)\}")


class HeaderFooterOperationHandler:
    capabilities = frozenset({"header_footer.link", "field.page"})
    composable = False

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Header/footer operations require SourceLocator")
            pattern = str((operation.get("value") or {}).get("pattern", ""))
            tokens = list(_TOKEN.finditer(pattern))
            if not tokens:
                raise ValueError("Page-number pattern contains no supported field tokens")
            written = 0
            reused = 0
            for section_index, section in enumerate(locator_or_indexes.document.sections):
                footer = section.footer
                paragraph = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
                if paragraph.text.strip() or any(node.tag.endswith("fldChar") for node in paragraph._p.iter()):
                    reused += 1
                    continue
                cursor = 0
                for match in tokens:
                    if match.start() > cursor:
                        run = paragraph.add_run(pattern[cursor:match.start()])
                        run._r.get_or_add_rPr()
                    instruction = match.group(1)
                    cached = "1"
                    for field_run in _field_runs(instruction, cached, None):
                        paragraph._p.append(field_run)
                    cursor = match.end()
                if cursor < len(pattern):
                    paragraph.add_run(pattern[cursor:])
                written += 1
            field_delta = {token: written for token in sorted({match.group(1) for match in tokens})}
            return {"status": "written" if written else "reused", "sections_written": written, "sections_reused": reused}, {"field_delta": field_delta}, [{"kind": "header_footer", "sections_written": written, "sections_reused": reused}]

        return execute_safely(operation, run)
