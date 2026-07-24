from __future__ import annotations

import hashlib
from pathlib import Path

from docx import Document

from document_engine.raw.schema import RawDocument, RawItem
from document_engine.raw.validator import validate_raw_document
from document_engine.utils.errors import InputDocxError

from .docx_block_stream import iter_docx_blocks
from .docx_feature_extractor import extract_block_features
from .package_inventory import inspect_docx_package, visible_text_hash


class DocxAdapter:
    """High-fidelity DOCX fact adapter preserving exact body object order."""

    extractor_version = "docx-extractor-v2"

    def extract(self, path: str | Path) -> RawDocument:
        source = Path(path).resolve()
        inventory = inspect_docx_package(source)
        document = Document(str(source))
        document_id = f"doc_{inventory['source_sha256'].split(':', 1)[-1][:16]}"
        raw = RawDocument(
            document_id=document_id,
            source_path=str(source),
            source_format="docx",
            source_sha256=inventory["source_sha256"],
            text_summary_hash=visible_text_hash(source),
            extractor_version=self.extractor_version,
            source_inventory=inventory,
        )

        for block in iter_docx_blocks(document):
            facts = extract_block_features(block, document)
            raw.items.append(
                RawItem(
                    source_ref=block.source_ref,
                    raw_type=block.kind,
                    text=facts["text"],
                    order_index=block.source_ref.body_order,
                    style_features=facts["style_features"],
                    layout_features=facts["layout_features"],
                    content_features=facts["content_features"],
                    relationships=facts["relationships"],
                    metadata={"legacy_ref": block.source_ref.legacy_ref},
                    content=facts["content"],
                )
            )

        raw.metadata.update(
            {
                "body_blocks": len(raw.items),
                "paragraphs": inventory["paragraph_count"],
                "tables": inventory["table_count"],
                "images": inventory["image_relationship_count"],
                "extractor": "python-docx+ooxml-body-stream",
                "schema_version": raw.version,
            }
        )
        issues = validate_raw_document(raw)
        if issues:
            raise InputDocxError("Extracted RawDocument failed validation.", details={"issues": issues})
        # Extraction must be read-only; re-hash after parsing to detect accidental writes.
        if inspect_docx_package(source)["source_sha256"] != raw.source_sha256:
            raise InputDocxError("Source DOCX changed during extraction.")
        return raw
