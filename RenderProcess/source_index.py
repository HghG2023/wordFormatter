from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional


@dataclass
class SourceIndex:
    paragraphs: Dict[str, Any] = field(default_factory=dict)
    tables: Dict[str, Any] = field(default_factory=dict)
    images: Dict[str, Any] = field(default_factory=dict)

    def resolve(self, refs: Iterable[str]) -> Optional[Any]:
        for ref in refs:
            if ref in self.paragraphs:
                return self.paragraphs[ref]
            if ref in self.tables:
                return self.tables[ref]
            if ref in self.images:
                return self.images[ref]
        return None


def build_source_index(word_doc: Any, render_doc: Dict[str, Any]) -> SourceIndex:
    refs = _collect_source_refs(render_doc)
    index = SourceIndex()

    for ref in refs:
        if ref.startswith("word-paragraph:"):
            number = _parse_int_ref(ref)
            if number is not None:
                target = _safe_get(lambda: word_doc.Paragraphs(number))
                if target is not None:
                    index.paragraphs[ref] = target
        elif ref.startswith("paragraph:"):
            number = _parse_int_ref(ref)
            if number is not None:
                target = _safe_get(lambda: word_doc.Paragraphs(number + 1))
                if target is not None:
                    index.paragraphs[ref] = target
        elif ref.startswith("table:"):
            number = _parse_int_ref(ref)
            if number is not None:
                target = _safe_get(lambda: word_doc.Tables(number + 1))
                if target is not None:
                    index.tables[ref] = target
        elif ref.startswith("image:"):
            index.images[ref] = _resolve_image(word_doc, ref)

    return index


def _collect_source_refs(render_doc: Dict[str, Any]) -> List[str]:
    refs: List[str] = []
    for section in render_doc.get("sections", []):
        for node in section.get("body", []):
            _collect_node_refs(node, refs)
    return list(dict.fromkeys(refs))


def _collect_node_refs(node: Dict[str, Any], refs: List[str]) -> None:
    refs.extend(node.get("source_refs", []))
    for child in node.get("children", []):
        _collect_node_refs(child, refs)


def _parse_int_ref(ref: str) -> Optional[int]:
    try:
        return int(ref.split(":", 1)[1])
    except (IndexError, ValueError):
        return None


def _resolve_image(word_doc: Any, ref: str) -> Optional[Any]:
    image_id = ref.split(":", 1)[1]
    if image_id.startswith("IMG_INLINE_"):
        try:
            return word_doc.InlineShapes(int(image_id.rsplit("_", 1)[1]) + 1)
        except Exception:
            return None
    try:
        return word_doc.InlineShapes(int(image_id) + 1)
    except Exception:
        return None


def _safe_get(factory):
    try:
        return factory()
    except Exception:
        return None
