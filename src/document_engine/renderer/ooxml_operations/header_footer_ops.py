from __future__ import annotations

import re
from typing import Any, Dict

from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from lxml import etree

from document_engine.renderer.source_locator import SourceLocator

from .base import execute_safely
from .field_ops import _field_runs


_TOKEN = re.compile(r"\{(?P<field>PAGE|NUMPAGES|SECTIONPAGES|STYLEREF)(?::(?P<argument>[^{}]+))?\}")


class HeaderFooterOperationHandler:
    capabilities = frozenset({"header_footer.link", "field.page"})
    composable = False

    def execute(self, operation: Dict[str, Any], locator_or_indexes: Any):
        def run():
            if not isinstance(locator_or_indexes, SourceLocator):
                raise ValueError("Header/footer operations require SourceLocator")
            value = dict(operation.get("value") or {})
            legacy_pattern = value.get("pattern")
            if legacy_pattern is not None and not value.get("patterns"):
                if not _TOKEN.search(str(legacy_pattern)):
                    raise ValueError("Page-number pattern contains no supported field tokens")
                value["patterns"] = {"footer": {"default": str(legacy_pattern)}}
                value["_legacy_pattern"] = True
            if value.get("different_odd_even") is not None:
                locator_or_indexes.document.settings.odd_and_even_pages_header_footer = bool(value["different_odd_even"])
            written = 0
            reused = 0
            preserved = 0
            field_delta: dict[str, int] = {}
            for section_index, section in enumerate(locator_or_indexes.document.sections):
                settings = _section_settings(value, section_index)
                if settings.get("different_first_page") is not None:
                    section.different_first_page_header_footer = bool(settings["different_first_page"])
                link_policy = str(settings.get("link_to_previous", "preserve"))
                patterns = dict(settings.get("patterns") or {})
                for story_name, story in _stories(section).items():
                    if link_policy != "preserve" and section_index > 0:
                        story.is_linked_to_previous = link_policy == "link"
                    story_type, variant = story_name.split(".", 1)
                    story_patterns = patterns.get(story_type, {})
                    pattern = story_patterns.get(variant) if isinstance(story_patterns, dict) else None
                    if pattern is None:
                        continue
                    paragraph = story.paragraphs[0] if story.paragraphs else story.add_paragraph()
                    requested = str(pattern)
                    current = _paragraph_pattern(paragraph._p)
                    if current == requested:
                        reused += 1
                        continue
                    if current and not bool(settings.get("replace_content", False)):
                        if settings.get("_legacy_pattern"):
                            reused += 1
                        else:
                            preserved += 1
                        continue
                    before = _field_counts(paragraph._p)
                    _clear_paragraph(paragraph._p)
                    _write_pattern(paragraph, requested)
                    paragraph._p.set(qn("w:rsidR"), "F0F0F0F4")
                    alignment = str(settings.get("alignment", "preserve"))
                    if alignment != "preserve":
                        paragraph.alignment = {
                            "left": WD_ALIGN_PARAGRAPH.LEFT,
                            "center": WD_ALIGN_PARAGRAPH.CENTER,
                            "right": WD_ALIGN_PARAGRAPH.RIGHT,
                        }[alignment]
                    after = _field_counts(paragraph._p)
                    for field_type in set(before) | set(after):
                        delta = after.get(field_type, 0) - before.get(field_type, 0)
                        if delta:
                            field_delta[field_type] = field_delta.get(field_type, 0) + delta
                    written += 1
            status = "written" if written else "reused"
            actual = {
                "status": status, "sections_written": written, "sections_reused": reused,
                "stories_preserved": preserved,
            }
            return actual, {"field_delta": field_delta}, [{"kind": "header_footer", **actual}]

        return execute_safely(operation, run)


def _stories(section: Any) -> dict[str, Any]:
    return {
        "header.default": section.header,
        "header.even": section.even_page_header,
        "header.first": section.first_page_header,
        "footer.default": section.footer,
        "footer.even": section.even_page_footer,
        "footer.first": section.first_page_footer,
    }


def _section_settings(value: dict[str, Any], index: int) -> dict[str, Any]:
    result = dict(value)
    result.pop("section_overrides", None)
    for override in value.get("section_overrides", []):
        if isinstance(override, dict) and int(override.get("index", -1)) == index:
            for key, item in override.items():
                if key == "patterns" and isinstance(item, dict):
                    merged = dict(result.get("patterns") or {})
                    for story, patterns in item.items():
                        merged[story] = {**dict(merged.get(story) or {}), **dict(patterns or {})}
                    result["patterns"] = merged
                elif key != "index":
                    result[key] = item
    return result


def _write_pattern(paragraph: Any, pattern: str) -> None:
    cursor = 0
    for match in _TOKEN.finditer(pattern):
        if match.start() > cursor:
            paragraph.add_run(pattern[cursor:match.start()])
        field_type = match.group("field")
        argument = str(match.group("argument") or "").strip()
        instruction = field_type
        if field_type == "STYLEREF":
            target_style = argument or "1"
            instruction = f'STYLEREF "{target_style.replace(chr(34), chr(34) * 2)}"'
        for field_run in _field_runs(instruction, "1", None):
            paragraph._p.append(field_run)
        cursor = match.end()
    if cursor < len(pattern):
        paragraph.add_run(pattern[cursor:])


def _paragraph_pattern(paragraph: Any) -> str:
    values: list[str] = []
    stack: list[dict[str, Any]] = []
    for element in paragraph.iter():
        local = etree.QName(element).localname
        if local == "fldChar":
            kind = str(element.get(qn("w:fldCharType"), "")).casefold()
            if kind == "begin":
                stack.append({"instruction": [], "in_result": False})
            elif kind == "separate" and stack:
                stack[-1]["in_result"] = True
            elif kind == "end" and stack:
                frame = stack.pop()
                instruction = " ".join("".join(frame["instruction"]).split())
                field_type, _, argument = instruction.partition(" ")
                if field_type.upper() == "STYLEREF":
                    argument = argument.strip().strip('"').replace('""', '"') or "1"
                    values.append(f"{{STYLEREF:{argument}}}")
                else:
                    values.append("{" + field_type.upper() + "}")
            continue
        if local == "instrText" and stack:
            stack[-1]["instruction"].append(element.text or "")
        elif local == "t" and not any(frame["in_result"] for frame in stack):
            values.append(element.text or "")
    return "".join(values)


def _field_counts(paragraph: Any) -> dict[str, int]:
    result: dict[str, int] = {}
    for node in paragraph.iter():
        if etree.QName(node).localname != "instrText":
            continue
        field_type = " ".join((node.text or "").split()).split(" ", 1)[0].upper()
        if field_type:
            result[field_type] = result.get(field_type, 0) + 1
    return result


def _clear_paragraph(paragraph: Any) -> None:
    for child in list(paragraph):
        if etree.QName(child).localname != "pPr":
            paragraph.remove(child)
