from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from docx import Document

from document_engine.contracts.source_reference import SourceReference, parse_source_ref, source_id_of
from document_engine.input.docx_block_stream import DocxBlock, iter_docx_blocks
from document_engine.utils.errors import SourceReferenceError


class SourceLocator:
    """Resolve structured source refs back to exact in-place DOCX objects."""

    def __init__(self, path_or_document: str | Path | Any) -> None:
        self.document = path_or_document if hasattr(path_or_document, "_element") else Document(str(path_or_document))
        self.blocks: Dict[str, DocxBlock] = {block.source_ref.source_id: block for block in iter_docx_blocks(self.document)}
        self.legacy: Dict[str, DocxBlock] = {block.source_ref.legacy_ref: block for block in self.blocks.values()}

    def resolve(self, source_ref: Any, *, expected_kind: str | None = None, verify_fingerprint: bool = True) -> Any:
        """Resolve and verify source identity; never silently choose another object."""

        parsed = parse_source_ref(source_ref)
        if isinstance(parsed, SourceReference):
            block = self.blocks.get(parsed.source_id)
            if block is None:
                raise SourceReferenceError("Source id is not present in the target DOCX.", details={"source_id": parsed.source_id})
            actual = block.source_ref
            if parsed.part_name != actual.part_name or parsed.body_order != actual.body_order:
                raise SourceReferenceError("Source reference location changed.", details={"source_id": parsed.source_id})
            if expected_kind and actual.object_kind != expected_kind:
                raise SourceReferenceError(
                    "Source object kind does not match the operation precondition.",
                    details={"source_id": parsed.source_id, "expected": expected_kind, "actual": actual.object_kind},
                )
            if verify_fingerprint and parsed.fingerprint and parsed.fingerprint != actual.fingerprint:
                raise SourceReferenceError("Source object fingerprint changed.", details={"source_id": parsed.source_id})
        else:
            block = self.legacy.get(str(parsed))
            if block is None:
                raise SourceReferenceError("Legacy source reference is not present in the target DOCX.", details={"source_ref": str(parsed)})
        return block.table if block.table is not None else block.paragraph if block.paragraph is not None else block.element

    def source_id(self, source_ref: Any) -> str:
        return source_id_of(source_ref)
