from __future__ import annotations

from pathlib import Path

from document_engine.raw.schema import RawDocument, RawItem


class TxtAdapter:
    def extract(self, path: str | Path) -> RawDocument:
        source = Path(path)
        raw = RawDocument(source_path=str(source), source_format="txt")
        for index, line in enumerate(source.read_text(encoding="utf-8").splitlines()):
            raw.items.append(
                RawItem(
                    source_ref=f"paragraph:{index}",
                    raw_type="paragraph",
                    text=line.strip(),
                    position={"index": index},
                    metadata={"source": "txt"},
                )
            )
        raw.metadata["paragraphs"] = len(raw.items)
        return raw

