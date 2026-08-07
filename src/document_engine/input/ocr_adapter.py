from __future__ import annotations

import json
from pathlib import Path

from document_engine.raw.schema import RawDocument, RawItem


class OcrJsonAdapter:
    def extract(self, path: str | Path) -> RawDocument:
        source = Path(path)
        payload = json.loads(source.read_text(encoding="utf-8"))
        blocks = payload.get("blocks") if isinstance(payload, dict) else payload
        raw = RawDocument(source_path=str(source), source_format="ocr_json")
        for index, block in enumerate(blocks or []):
            text = block.get("text", "") if isinstance(block, dict) else str(block)
            raw.items.append(
                RawItem(
                    source_ref=f"ocr:{index}",
                    raw_type="paragraph",
                    text=text,
                    position=block.get("bbox", {}) if isinstance(block, dict) else {},
                    metadata=block if isinstance(block, dict) else {},
                )
            )
        raw.metadata["paragraphs"] = len(raw.items)
        return raw

