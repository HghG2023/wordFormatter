from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Mapping

from docx import Document
from lxml import etree

from document_engine.input.docx_block_stream import iter_docx_blocks
from document_engine.input.package_inventory import sha256_file
from document_engine.refinement.contracts import TextSpan
from document_engine.utils.hashing import canonical_hash
from document_engine.utils.wml_text import is_wml

from .cleanup import analyze_whitespace, classify_empty_paragraph
from .configuration import resolve_micro_typography_config
from .contracts import ContextPath, LanguageSpan, MicroTypographyAnalysis, ParagraphAnalysis
from .hashing import business_content_hash, exact_visible_text_hash, sha256_text
from .policy_resolver import TextPolicyResolver
from .segmentation import classify_tokens, protection_reasons, resolve_language, script_of, segment_graphemes, token_at
from .segmentation.run_span_mapper import RunMapEntry, map_runs
from .table_profile import enabled_table_profile, header_row_count


class MicroTypographyAnalyzer:
    """Single-pass body/table analyzer with deterministic identifiers and hashes."""

    def __init__(self, config: Mapping[str, Any] | None = None) -> None:
        self.config = resolve_micro_typography_config(config)
        self.table_profile = enabled_table_profile(self.config)

    def analyze(
        self,
        source: str | Path,
        *,
        semantic_roles: Mapping[str, str] | None = None,
        object_ids: Mapping[str, str] | None = None,
    ) -> MicroTypographyAnalysis:
        started = time.perf_counter()
        path = Path(source).resolve()
        document = Document(str(path))
        roles = dict(semantic_roles or {})
        objects = dict(object_ids or {})
        paragraphs: list[ParagraphAnalysis] = []
        section_index = 0
        body_empty_count = 0
        for block in iter_docx_blocks(document):
            source_id = block.source_ref.source_id
            if block.kind in {"paragraph", "figure_container"} and block.paragraph is not None:
                role = roles.get(source_id, "body")
                object_id = objects.get(source_id, f"paragraph:{source_id}")
                context = ContextPath(
                    part="document", story_id="main", section_id=f"section_{section_index:04d}",
                    container_type="body", container_id="document:body", semantic_role=role,
                    object_id=object_id, paragraph_id=source_id,
                    logical_position={"body_order": block.source_ref.body_order, "paragraph_index": block.source_ref.paragraph_index},
                )
                analysis = self._paragraph(source_id, block.paragraph._p, context, table_address=None)
                if analysis.text.strip():
                    body_empty_count = 0
                else:
                    finding = classify_empty_paragraph(
                        source_id, object_id, block.paragraph._p, context,
                        consecutive_index=body_empty_count, config=self.config.get("cleanup", {}),
                    )
                    body_empty_count += 1
                    if finding:
                        analysis.cleanup_findings.append(finding)
                paragraphs.append(analysis)
                if block.has_section_break:
                    section_index += 1
            elif block.kind == "table" and block.table is not None:
                body_empty_count = 0
                table_header_rows = header_row_count(block.table, self.table_profile or {"header_rows": 1})
                # Hold element proxies themselves. ``id(element)`` is not a
                # stable merged-cell key because lxml may recycle temporary
                # Python proxies while iterating a large table.
                seen_paragraphs: set[Any] = set()
                for row_index, row in enumerate(block.table.rows):
                    for column_index, cell in enumerate(row.cells):
                        paragraph_count = len(cell.paragraphs)
                        non_empty_count = sum(1 for item in cell.paragraphs if item.text.strip())
                        for paragraph_index, paragraph in enumerate(cell.paragraphs):
                            marker = paragraph._p
                            if marker in seen_paragraphs:
                                continue
                            seen_paragraphs.add(marker)
                            address = {"row": row_index, "column": column_index, "paragraph": paragraph_index}
                            paragraph_id = f"{source_id}:r{row_index}:c{column_index}:p{paragraph_index}"
                            role = "table.header" if row_index < table_header_rows else "table.body"
                            context = ContextPath(
                                part="document", story_id="main", section_id=f"section_{section_index:04d}",
                                container_type="table_cell", container_id=f"table:{source_id}", semantic_role=role,
                                object_id=f"table:{source_id}:r{row_index}:c{column_index}", paragraph_id=paragraph_id,
                                relation="first_in_cell" if paragraph_index == 0 else "last_in_cell" if paragraph_index == len(cell.paragraphs) - 1 else None,
                                logical_position={"body_order": block.source_ref.body_order, **address},
                            )
                            analysis = self._paragraph(source_id, paragraph._p, context, table_address=address)
                            finding = classify_empty_paragraph(
                                source_id, context.object_id, paragraph._p, context,
                                consecutive_index=0, config=self.config.get("cleanup", {}),
                                table_profile=self.table_profile, table_address=address,
                                table_paragraph_count=paragraph_count, table_non_empty_count=non_empty_count,
                                table_paragraph_index=paragraph_index,
                            )
                            if finding:
                                analysis.cleanup_findings.append(finding)
                            paragraphs.append(analysis)
        resolver = TextPolicyResolver(self.config)
        policies = [resolver.resolve(item.context, span) for item in paragraphs for span in item.language_spans]
        exact_hash = exact_visible_text_hash(item.text for item in paragraphs)
        business_hash = business_content_hash(item.text for item in paragraphs)
        review_items = _review_items(paragraphs)
        return MicroTypographyAnalysis(
            source_sha256=sha256_file(path),
            config_hash=canonical_hash(self.config),
            exact_visible_text_hash=exact_hash,
            business_content_hash=business_hash,
            paragraphs=paragraphs,
            policies=policies,
            review_items=review_items,
            metrics={
                "paragraph_count": len(paragraphs),
                "character_count": sum(len(item.text) for item in paragraphs),
                "language_span_count": sum(len(item.language_spans) for item in paragraphs),
                "cleanup_finding_count": sum(len(item.cleanup_findings) for item in paragraphs),
                "protected_span_count": sum(1 for item in paragraphs for span in item.language_spans if span.protected),
                "analysis_ms": round((time.perf_counter() - started) * 1000, 3),
            },
        )

    def _paragraph(
        self,
        source_id: str,
        paragraph_element: Any,
        context: ContextPath,
        *,
        table_address: dict[str, int] | None,
    ) -> ParagraphAnalysis:
        text, runs = map_runs(paragraph_element)
        context = ContextPath(**{**context.to_dict(), "run_ids": tuple(item.run_id for item in runs)})
        tokens = classify_tokens(text)
        graphemes = segment_graphemes(text)
        scripts = _resolve_common_scripts([script_of(item.text) for item in graphemes])
        atom_data: list[dict[str, Any]] = []
        for grapheme, script in zip(graphemes, scripts):
            token = token_at(tokens, grapheme.start, grapheme.end)
            overlaps = [run for run in runs if run.start < grapheme.end and grapheme.start < run.end]
            risks = tuple(sorted({value for run in overlaps for value in run.risk_flags}))
            token_type = token.kind if token else _default_token_type(script, grapheme.text)
            reasons = protection_reasons(
                risk_flags=risks,
                token_type=token_type,
                xml_space_preserve=_xml_space_preserve(paragraph_element, grapheme.start, grapheme.end, runs),
                rtl_script=script in {"Arabic", "Hebrew"},
            )
            atom_data.append({
                "start": grapheme.start, "end": grapheme.end, "script": script,
                "language": resolve_language(script), "token_type": token_type,
                "protected": bool(reasons), "reasons": reasons,
            })
        spans = _coalesce(source_id, text, atom_data)
        structural_risks = tuple(sorted({value for run in runs for value in run.risk_flags}))
        findings = analyze_whitespace(
            source_id, context.object_id, text, context, tokens, self.config.get("cleanup", {}),
            structural_risks=structural_risks, table_address=table_address,
            table_profile=self.table_profile,
        )
        return ParagraphAnalysis(
            source_id=source_id,
            text=text,
            exact_visible_text_hash=sha256_text(text),
            business_content_hash=business_content_hash([text]),
            xml_hash=sha256_text(etree.tostring(paragraph_element, with_tail=False).decode("utf-8", "replace")),
            context=context,
            language_spans=spans,
            cleanup_findings=findings,
            table_address=table_address,
        )


def _coalesce(source_id: str, text: str, atoms: list[dict[str, Any]]) -> list[LanguageSpan]:
    result: list[LanguageSpan] = []
    for atom in atoms:
        signature = (atom["script"], atom["language"], atom["token_type"], atom["protected"], atom["reasons"])
        previous = result[-1] if result else None
        previous_signature = (
            previous.script, previous.language, previous.token_type,
            previous.protected, previous.protection_reasons,
        ) if previous else None
        if previous and previous.span.end == atom["start"] and previous_signature == signature:
            span = TextSpan(previous.span.start, atom["end"])
            result[-1] = LanguageSpan(
                previous.span_id, source_id, span, previous.script, previous.language,
                previous.token_type, previous.protected, previous.protection_reasons,
                text[span.start:span.end][:80],
            )
            continue
        digest = canonical_hash({"source": source_id, "span": [atom["start"], atom["end"]], "signature": signature})
        result.append(LanguageSpan(
            f"span_{digest.split(':', 1)[1][:20]}", source_id,
            TextSpan(atom["start"], atom["end"]), atom["script"], atom["language"],
            atom["token_type"], atom["protected"], atom["reasons"],
            text[atom["start"]:atom["end"]][:80],
        ))
    return result


def _resolve_common_scripts(values: list[str]) -> list[str]:
    strong = {"Han", "Latin", "Greek", "Cyrillic", "Hiragana", "Katakana", "Hangul", "Arabic", "Hebrew"}
    result = list(values)
    for index, value in enumerate(values):
        if value not in {"Common", "Inherited", "Digits"}:
            continue
        left = next((values[item] for item in range(index - 1, -1, -1) if values[item] in strong), None)
        right = next((values[item] for item in range(index + 1, len(values)) if values[item] in strong), None)
        if value == "Inherited" or (left and left == right):
            result[index] = left or right or value
    return result


def _default_token_type(script: str, value: str) -> str:
    if value.isspace():
        return "whitespace"
    if script == "Han":
        return "cjk_text"
    if script == "Digits":
        return "number"
    if script in {"Latin", "Greek", "Cyrillic"}:
        return "word"
    if script == "Emoji":
        return "emoji"
    return "punctuation"


def _xml_space_preserve(paragraph: Any, start: int, end: int, runs: list[RunMapEntry]) -> bool:
    # xml:space is only a protection reason when the target itself is whitespace;
    # this prevents ordinary text in a leading-space run from being overprotected.
    position = 0
    for node in paragraph.iter():
        if not is_wml(node, "t"):
            continue
        value = node.text or ""
        overlaps = position < end and start < position + len(value)
        if overlaps and value[start - position if start >= position else 0:end - position if end <= position + len(value) else len(value)].isspace():
            if any(etree.QName(key).localname == "space" and item == "preserve" for key, item in node.attrib.items()):
                return True
        position += len(value)
    return False


def _review_items(paragraphs: list[ParagraphAnalysis]) -> list[dict[str, Any]]:
    result = []
    for paragraph in paragraphs:
        for finding in paragraph.cleanup_findings:
            if finding.safe_to_apply:
                continue
            digest = canonical_hash({"finding": finding.finding_id, "reason": finding.review_reason})
            result.append({
                "review_id": f"review_{digest.split(':', 1)[1][:20]}",
                "code": "cleanup_preserved_not_proven_safe",
                "severity": "review",
                "source_id": paragraph.source_id,
                "object_id": finding.object_id,
                "finding_id": finding.finding_id,
                "reason": finding.review_reason,
                "blocking": False,
            })
    return result
