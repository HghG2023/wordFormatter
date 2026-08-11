from __future__ import annotations

from typing import Any, Dict, Mapping

from document_engine.raw.schema import RawDocument

from .recovery import recover_document_tree
from .schema import DocumentNode, DocumentTree


def build_document_tree(resolved_decisions: Dict[str, Any], raw_document: RawDocument | None = None) -> DocumentTree:
    """Build a tree from resolved decisions; legacy recognition input is translated first."""

    if resolved_decisions.get("schema_version") != "resolved-decisions-v1":
        resolved_decisions = _translate_legacy_recognition(resolved_decisions)
    raw_by_id = {item.source_id: item for item in raw_document.items} if raw_document else {}
    decisions = sorted(
        [dict(item) for item in resolved_decisions.get("decisions", [])],
        key=lambda item: _order_of(item, raw_by_id),
    )
    tree = DocumentTree(
        metadata={
            "source_path": raw_document.source_path if raw_document else resolved_decisions.get("source_path"),
            "document_id": raw_document.document_id if raw_document else resolved_decisions.get("document_id", ""),
            "request_hash": resolved_decisions.get("request_hash", ""),
        },
        audit_log=[dict(item) for item in resolved_decisions.get("audit_log", [])],
    )
    tree.nodes[tree.root_id] = DocumentNode(
        node_id=tree.root_id,
        node_type="document",
        semantic_role="document",
        parent_id=None,
        provenance={"created_by": "DocumentTreeBuilder", "generated": True},
        metadata={"generated": True},
    )

    heading_stack: list[tuple[int, str]] = []
    source_to_node: Dict[str, str] = {}
    for index, decision in enumerate(decisions, start=1):
        source_id = str(decision.get("source_id", ""))
        role = str(decision.get("role", "passthrough"))
        level = int(decision.get("level") or role.rsplit("_", 1)[-1]) if role.startswith("heading.level_") else None
        raw_item = raw_by_id.get(source_id)
        node_type = _node_type(role)
        node_id = f"node_{index:06d}"
        source_refs = [raw_item.source_ref] if raw_item else ([source_id] if source_id else [])
        metadata = {
            "order_index": raw_item.order_index if raw_item else index - 1,
            "raw_type": raw_item.raw_type if raw_item else decision.get("raw_type", "paragraph"),
            "review_required": bool(decision.get("review_required", False)),
            "review_reasons": list(decision.get("review_reasons", [])),
            "repairs": list(decision.get("repairs", [])),
        }
        for repair in metadata["repairs"]:
            if repair.get("repair_code") == "heading_level_repaired":
                metadata["original_level"] = repair.get("original_decision", {}).get("level")
        if level is not None:
            metadata["level"] = level
        if role == "caption.figure":
            metadata["caption_type"] = "figure"
        elif role == "caption.table":
            metadata["caption_type"] = "table"
        if decision.get("caption_binding"):
            metadata["caption_binding"] = dict(decision["caption_binding"])
        parent_id = heading_stack[-1][1] if heading_stack else tree.root_id
        if node_type == "heading":
            while heading_stack and heading_stack[-1][0] >= int(level):
                heading_stack.pop()
            parent_id = heading_stack[-1][1] if heading_stack else tree.root_id
        elif node_type == "document_title":
            parent_id = tree.root_id
        node = DocumentNode(
            node_id=node_id,
            node_type=node_type,
            semantic_role=role,
            source_refs=source_refs,
            text=raw_item.text if raw_item else str(decision.get("text", "")),
            confidence=float(decision.get("confidence", 0.0)),
            provenance={
                "created_by": "DocumentTreeBuilder",
                "source_id": source_id,
                "reason_codes": list(decision.get("reason_codes", [])),
                "original_decision": dict(decision.get("original_decision", {})),
            },
            metadata=metadata,
        )
        tree.add_node(node, parent_id)
        source_to_node[source_id] = node_id
        if node_type == "heading":
            heading_stack.append((int(level), node_id))

    for decision in decisions:
        binding = decision.get("caption_binding") or {}
        if binding.get("status") != "bound":
            continue
        caption_id = source_to_node.get(str(decision.get("source_id")))
        target_id = source_to_node.get(str(binding.get("target_source_id")))
        if caption_id and target_id:
            tree.nodes[caption_id].metadata["target_node_id"] = target_id
            caption_ids = tree.nodes[target_id].metadata.setdefault("caption_node_ids", [])
            if caption_id not in caption_ids:
                caption_ids.append(caption_id)
            tree.nodes[target_id].metadata["caption_node_id"] = caption_ids[0]
            tree.nodes[target_id].metadata.setdefault("caption_binding_confidences", {})[caption_id] = binding.get("confidence")
            tree.nodes[target_id].metadata["caption_binding_confidence"] = tree.nodes[target_id].metadata["caption_binding_confidences"].get(caption_ids[0])
            tree.nodes[caption_id].metadata["caption_role"] = "primary" if caption_id == caption_ids[0] else "secondary"
    return recover_document_tree(tree)


def _node_type(role: str) -> str:
    if role.startswith("heading.level_"):
        return "heading"
    mapping = {
        "paragraph.normal": "paragraph",
        "figure": "figure",
        "figure.container": "figure",
        "caption.figure": "caption",
        "table": "table",
        "table.normal": "table",
        "caption.table": "caption",
        "document_title": "document_title",
        "unknown": "unknown",
        "passthrough": "passthrough",
    }
    return mapping.get(role, role.replace(".", "_"))


def _order_of(decision: Dict[str, Any], raw_by_id: Dict[str, Any]) -> int:
    raw_item = raw_by_id.get(str(decision.get("source_id", "")))
    return raw_item.order_index if raw_item else int(decision.get("order_index", 0))


def _translate_legacy_recognition(recognition: Dict[str, Any]) -> Dict[str, Any]:
    """Translate historical recognition artifacts at the deprecated boundary only."""

    decisions = []
    heading_levels: list[int] = []
    for order, result in enumerate(recognition.get("results", [])):
        candidate = result.get("final_candidate") or _best_candidate(result.get("candidate_types", []))
        candidate_type = str(candidate.get("type", "paragraph"))
        level = int(candidate.get("level", 1)) if candidate_type == "heading" else None
        if candidate_type == "heading":
            role = f"heading.level_{level}"
        elif candidate_type == "paragraph":
            role = "paragraph.normal"
        elif candidate_type == "caption":
            role = f"caption.{candidate.get('metadata', {}).get('caption_type', 'figure')}"
        elif candidate_type == "table":
            role = "table.normal"
        elif candidate_type in {"figure", "image"}:
            role = "figure.container"
        else:
            role = candidate_type
        repairs = []
        if candidate_type == "heading":
            original_level = int(level)
            if not heading_levels and level > 1:
                level = 1
            elif heading_levels and level > heading_levels[-1] + 1:
                level = heading_levels[-1] + 1
            if level != original_level:
                role = f"heading.level_{level}"
                repairs.append(
                    {
                        "repair_code": "heading_level_repaired",
                        "repair_reason": "Legacy heading hierarchy was normalized at the compatibility boundary.",
                        "original_decision": {**dict(candidate), "level": original_level},
                        "resolved_decision": {"role": role, "level": level},
                        "confidence_delta": 0.0,
                    }
                )
            while heading_levels and heading_levels[-1] >= int(level):
                heading_levels.pop()
            heading_levels.append(int(level))
        decisions.append(
            {
                "source_id": str(result.get("source_ref", "")),
                "role": role,
                "level": level,
                "confidence": float(candidate.get("confidence", result.get("confidence", 0.0))),
                "reason_codes": ["legacy_recognition_translation"],
                "original_decision": dict(candidate),
                "order_index": order,
                "raw_type": result.get("raw_type", "paragraph"),
                "text": result.get("text", ""),
                "repairs": repairs,
                "review_required": False,
                "review_reasons": [],
            }
        )
    # Preserve deterministic adjacent caption behavior for historical callers;
    # the enterprise workflow uses the scored resolver binding model.
    for index, decision in enumerate(decisions):
        if decision["role"] == "caption.table" and index + 1 < len(decisions) and decisions[index + 1]["role"] == "table.normal":
            decision["caption_binding"] = {"status": "bound", "target_source_id": decisions[index + 1]["source_id"], "confidence": 1.0}
        elif decision["role"] == "caption.figure" and index > 0 and decisions[index - 1]["role"] == "figure.container":
            decision["caption_binding"] = {"status": "bound", "target_source_id": decisions[index - 1]["source_id"], "confidence": 1.0}
    legacy_audit = [{"code": "legacy_recognition_translated", "status": "deprecated"}]
    for decision in decisions:
        for repair in decision.get("repairs", []):
            legacy_audit.append(
                {
                    "severity": "warning",
                    "code": repair.get("repair_code"),
                    "source_ref": decision.get("source_id"),
                    "message": repair.get("repair_reason"),
                }
            )
    return {
        "schema_version": "resolved-decisions-v1",
        "source_path": recognition.get("source_path"),
        "request_hash": "legacy",
        "decisions": decisions,
        "audit_log": legacy_audit,
    }


def _best_candidate(candidates: list[Mapping[str, Any]]) -> Dict[str, Any]:
    return dict(max(candidates, key=lambda item: float(item.get("confidence", 0)))) if candidates else {"type": "paragraph", "confidence": 0.5}
