from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, Mapping

from document_engine.contracts.source_reference import source_id_of
from document_engine.tree.schema import DocumentTree

from .contracts import NativeWordInventory


RESERVED_BOOKMARKS = {"_GoBack"}
_SAFE = re.compile(r"[^A-Za-z0-9_]")


@dataclass
class ObjectIdentity:
    object_id: str
    object_type: str
    tree_node_id: str
    source_id: str
    generated_id: str
    bookmark_name: str
    bookmark_id: int | None = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ObjectRegistry:
    schema_version: str = "object-registry-v1"
    objects: Dict[str, ObjectIdentity] = field(default_factory=dict)
    by_node: Dict[str, str] = field(default_factory=dict)
    by_source: Dict[str, str] = field(default_factory=dict)
    existing_bookmark_names: set[str] = field(default_factory=set)
    existing_bookmark_ids: set[int] = field(default_factory=set)

    @classmethod
    def build(cls, tree: DocumentTree, inventory: NativeWordInventory) -> "ObjectRegistry":
        registry = cls(
            existing_bookmark_names={item.name for item in inventory.bookmarks},
            existing_bookmark_ids={int(item.bookmark_id) for item in inventory.bookmarks if str(item.bookmark_id).isdigit()},
        )
        for node in tree.nodes.values():
            object_type = _object_type(node.node_type, node.semantic_role)
            if object_type is None:
                continue
            source_id = source_id_of(node.source_refs[0]) if node.source_refs else f"generated:{node.node_id}"
            object_id = f"{object_type}:{source_id}"
            generated_id = f"gen_{hashlib.sha256(object_id.encode('utf-8')).hexdigest()[:16]}"
            bookmark = deterministic_bookmark_name(object_id, registry.existing_bookmark_names)
            identity = ObjectIdentity(
                object_id=object_id,
                object_type=object_type,
                tree_node_id=node.node_id,
                source_id=source_id,
                generated_id=generated_id,
                bookmark_name=bookmark,
                bookmark_id=_existing_bookmark_id(bookmark, inventory),
                metadata={"semantic_role": node.semantic_role},
            )
            registry.objects[object_id] = identity
            registry.by_node[node.node_id] = object_id
            registry.by_source[source_id] = object_id
        return registry

    def get(self, object_id: str) -> ObjectIdentity | None:
        return self.objects.get(object_id)

    def for_node(self, node_id: str) -> ObjectIdentity | None:
        return self.objects.get(self.by_node.get(node_id, ""))

    def for_source(self, source_id: str) -> ObjectIdentity | None:
        return self.objects.get(self.by_source.get(source_id, ""))

    def allocate_bookmark_id(self) -> int:
        value = 0
        while value in self.existing_bookmark_ids:
            value += 1
        self.existing_bookmark_ids.add(value)
        return value

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "objects": {key: value.to_dict() for key, value in sorted(self.objects.items())},
            "by_node": dict(sorted(self.by_node.items())),
            "by_source": dict(sorted(self.by_source.items())),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ObjectRegistry":
        objects = {key: ObjectIdentity(**value) for key, value in data.get("objects", {}).items()}
        return cls(
            schema_version=str(data.get("schema_version", "object-registry-v1")),
            objects=objects,
            by_node={str(key): str(value) for key, value in data.get("by_node", {}).items()},
            by_source={str(key): str(value) for key, value in data.get("by_source", {}).items()},
        )


def deterministic_bookmark_name(object_id: str, existing: Iterable[str] = (), *, max_length: int = 40) -> str:
    """Generate a stable Word-safe name and resolve only true external collisions."""

    digest = hashlib.sha256(object_id.encode("utf-8")).hexdigest()[:16]
    prefix = _SAFE.sub("_", object_id.split(":", 1)[0])[:12] or "obj"
    if not prefix[0].isalpha():
        prefix = f"b_{prefix}"
    base = f"wf_{prefix}_{digest}"[:max_length]
    if base in RESERVED_BOOKMARKS:
        base = f"wf_{digest}"[:max_length]
    # A same deterministic name is considered reusable. Only case-folded
    # aliases with a different spelling need a deterministic suffix.
    existing_values = set(existing)
    collision = next((name for name in existing_values if name.casefold() == base.casefold()), None)
    if collision is None or collision == base:
        return base
    suffix = hashlib.sha256((object_id + collision).encode("utf-8")).hexdigest()[:6]
    return f"{base[: max_length - 7]}_{suffix}"


def _object_type(node_type: str, semantic_role: str) -> str | None:
    if node_type in {"heading", "figure", "table", "formula", "appendix", "footnote", "endnote"}:
        return node_type
    if semantic_role.startswith("appendix"):
        return "appendix"
    if node_type == "caption":
        return None
    return None


def _existing_bookmark_id(name: str, inventory: NativeWordInventory) -> int | None:
    item = next((item for item in inventory.bookmarks if item.name == name and str(item.bookmark_id).isdigit()), None)
    return int(item.bookmark_id) if item else None
