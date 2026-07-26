from pathlib import Path

from document_engine.input.docx_block_stream import iter_docx_blocks
from document_engine.raw.extractor import extract_raw_document
from document_engine.raw.validator import validate_raw_document


ROOT = Path(__file__).resolve().parents[2]
INPUT = ROOT / "examples" / "enterprise" / "input.docx"


def test_docx_block_stream_is_ordered_and_stable() -> None:
    first = list(iter_docx_blocks(INPUT))
    second = list(iter_docx_blocks(INPUT))

    assert [block.source_ref.body_order for block in first] == list(range(len(first)))
    assert [block.kind for block in first] == [block.kind for block in second]
    assert [block.source_ref.to_dict() for block in first] == [block.source_ref.to_dict() for block in second]
    assert "figure_container" in [block.kind for block in first]
    assert "table" in [block.kind for block in first]
    assert first[-1].kind == "section_break"


def test_raw_document_contains_only_replayable_source_facts() -> None:
    raw = extract_raw_document(INPUT)

    assert raw.version == "raw-document-v2"
    assert raw.source_sha256.startswith("sha256:")
    assert raw.text_summary_hash.startswith("sha256:")
    assert not validate_raw_document(raw)
    assert [item.order_index for item in raw.items] == list(range(len(raw.items)))
    assert all(item.source_id.startswith("src_") for item in raw.items)
    assert all(item.source_ref.fingerprint.startswith("sha256:") for item in raw.items)
    assert raw.source_inventory["table_count"] == 1
    assert raw.source_inventory["image_relationship_count"] == 1
