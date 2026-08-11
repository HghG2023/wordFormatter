from __future__ import annotations

from typing import Any, Dict, Iterable

from document_engine.contracts.style_binding import StyleBinding
from document_engine.template.profile import TemplateProfile
from document_engine.template_style.anchor_detector import semantic_id_for_style_key
from document_engine.template_style.anchor_mapping import StyleAnchorMapping
from document_engine.tree.schema import DocumentTree
from document_engine.utils.errors import TemplateBindingError

from .dependency_collector import collect_style_dependencies
from .style_catalog import StyleCatalog


PARAGRAPH_ROLES = {
    "document_title",
    *{f"heading.level_{level}" for level in range(1, 7)},
    "paragraph.normal",
    "figure.container",
    "caption.figure",
    "caption.table",
    "caption.formula",
    "formula.normal",
    "appendix.heading",
    "paragraph.quote",
    "paragraph.note",
    "paragraph.warning",
    "paragraph.conclusion",
    "paragraph.recommendation",
    "paragraph.example",
    "paragraph.code",
    "footnote.normal",
    "endnote.normal",
    "bibliography.entry",
    "list.item",
    "step",
    "clause",
    "toc.heading",
    *{f"toc.level_{level}" for level in range(1, 10)},
}
TABLE_ROLES = {"table.normal"}

ROLE_FALLBACKS = {
    "formula.normal": ("caption.formula", "paragraph.normal"),
    "appendix.heading": ("appendix.normal", "heading.level_1"),
    "footnote.normal": ("paragraph.normal",),
    "endnote.normal": ("paragraph.normal",),
    "bibliography.entry": ("paragraph.normal",),
    "list.item": ("paragraph.normal",),
    "step": ("paragraph.normal",),
    "clause": ("paragraph.normal",),
    "toc.heading": ("paragraph.normal",),
    **{f"paragraph.{name}": ("paragraph.normal",) for name in ("quote", "note", "warning", "conclusion", "recommendation", "example", "code")},
    **{f"toc.level_{level}": ("paragraph.normal",) for level in range(1, 10)},
}

LEGACY_PROFILE_ROLE_ALIASES = {
    "appendix.heading": ("appendix.normal",),
}


def required_semantic_roles(tree: DocumentTree) -> list[str]:
    """Return implemented style-bearing roles actually used by the tree."""

    roles = {
        node.semantic_role
        for node in tree.nodes.values()
        if node.semantic_role in PARAGRAPH_ROLES | TABLE_ROLES
    }
    return sorted(roles)


class StyleBindingResolver:
    """Resolve semantic roles to one exact style before rendering begins."""

    def resolve(
        self,
        tree: DocumentTree,
        profile: TemplateProfile,
        catalog: StyleCatalog,
        anchor_mapping: StyleAnchorMapping | None = None,
        *,
        strict: bool = True,
        required_roles: Iterable[str] = (),
        fallback_styles: Dict[str, Any] | None = None,
        allow_semantic_role_fallback: bool = True,
    ) -> Dict[str, Any]:
        bindings: list[StyleBinding] = []
        issues: list[Dict[str, Any]] = []
        required = sorted(set(required_semantic_roles(tree)) | {str(role) for role in required_roles})
        fallback_styles = dict(fallback_styles or {})
        chosen: Dict[str, tuple[Any, str, float]] = {}
        configured_fallbacks: Dict[str, Dict[str, Any]] = {}
        for role in required:
            expected_type = "table" if role in TABLE_ROLES else "paragraph"
            anchor = _anchor_for_role(anchor_mapping, role)
            if anchor:
                candidates = [value for value in (anchor.style_id, anchor.style_name) if value]
                resolved = [catalog.resolve_unique(value, expected_type) for value in candidates]
                unique = {entry.style_id: entry for entry in resolved if entry is not None}
                if len(unique) == 1:
                    binding_source = "actual_content_anchor" if anchor.source in {
                        "explicit_marker",
                        "anchor_table",
                        "user_hint",
                        "ai_content",
                        "content_semantics",
                        "content_rule",
                        "frequency_used",
                    } else "style_definition_fallback"
                    chosen[role] = (next(iter(unique.values())), binding_source, float(anchor.confidence))
                else:
                    issues.append(
                        {
                            "code": "style_anchor_unresolvable",
                            "semantic_role": role,
                            "source": anchor.source,
                            "style_id": anchor.style_id,
                            "style_name": anchor.style_name,
                        }
                    )
            if role in chosen:
                continue
            explicit = profile.style_for(role)
            if explicit and ("," in explicit or "，" in explicit):
                issues.append({"code": "ambiguous_style_candidate_string", "semantic_role": role, "value": explicit})
                continue
            if explicit:
                entry = catalog.resolve_unique(explicit, expected_type)
                if entry:
                    chosen[role] = (entry, "explicit_profile_fallback", 1.0)
                    continue
                issues.append(
                    {
                        "code": "TEMPLATE_STYLE_MISSING",
                        "semantic_role": role,
                        "candidate": explicit,
                        "expected_type": expected_type,
                        "mapping_source": "explicit_profile",
                    }
                )
                continue
            legacy_candidate = next(
                (
                    profile.style_for(alias)
                    for alias in LEGACY_PROFILE_ROLE_ALIASES.get(role, ())
                    if profile.style_for(alias)
                ),
                None,
            )
            if legacy_candidate:
                entry = catalog.resolve_unique(legacy_candidate, expected_type)
                if entry:
                    chosen[role] = (entry, "legacy_profile_alias", 1.0)
                    continue
                issues.append(
                    {
                        "code": "TEMPLATE_STYLE_MISSING",
                        "semantic_role": role,
                        "candidate": legacy_candidate,
                        "expected_type": expected_type,
                        "mapping_source": "legacy_profile_alias",
                    }
                )
                continue
            # A DOCX template can contain a built-in heading style even when
            # that level is not represented by an example paragraph and is
            # therefore absent from the extracted semantic profile. Use that
            # exact template-owned style only when no explicit profile mapping
            # was supplied; an invalid explicit mapping must still block.
            if explicit is None and role.startswith("heading.level_"):
                level = role.rsplit("_", 1)[-1]
                entry = catalog.resolve_unique(f"Heading {level}", "paragraph")
                if entry:
                    chosen[role] = (entry, "template_catalog_fallback", 0.95)
                    continue
            # The configured fallback identity may itself already exist in the
            # template (for example built-in TOC1..TOC9 styles). In that case
            # the template remains authoritative and the style is imported;
            # only a truly absent exact identity is materialized from config.
            if role in fallback_styles:
                spec = dict(fallback_styles[role])
                candidates = [str(spec.get("style_id", "")), str(spec.get("style_name", ""))]
                resolved = [catalog.resolve_unique(value, expected_type) for value in candidates if value]
                unique = {entry.style_id: entry for entry in resolved if entry is not None}
                if len(unique) == 1:
                    chosen[role] = (next(iter(unique.values())), "template_catalog_fallback", 0.95)
                    continue
                if len(unique) > 1:
                    issues.append({
                        "code": "fallback_style_identity_ambiguous", "semantic_role": role,
                        "style_id": spec.get("style_id"), "style_name": spec.get("style_name"),
                        "candidate_style_ids": sorted(unique),
                    })
                    continue
            if role in fallback_styles:
                spec = dict(fallback_styles[role])
                based_on = str(spec.get("based_on", ""))
                fallback_type = str(spec.get("style_type", expected_type))
                if fallback_type != expected_type:
                    issues.append(
                        {
                            "code": "fallback_style_type_mismatch",
                            "semantic_role": role,
                            "style_type": fallback_type,
                            "expected_type": expected_type,
                        }
                    )
                    continue
                if based_on and catalog.resolve_unique(based_on, fallback_type) is None:
                    issues.append(
                        {
                            "code": "fallback_based_on_unresolvable",
                            "semantic_role": role,
                            "based_on": based_on,
                            "expected_type": fallback_type,
                        }
                    )
                    continue
                configured_fallbacks[role] = spec
                continue
            semantic_candidate = None
            if allow_semantic_role_fallback:
                semantic_candidate = next(
                    (
                        profile.style_for(fallback)
                        for fallback in ROLE_FALLBACKS.get(role, ())
                        if profile.style_for(fallback)
                    ),
                    None,
                )
            if semantic_candidate:
                entry = catalog.resolve_unique(semantic_candidate, expected_type)
                if entry:
                    chosen[role] = (entry, "semantic_role_fallback", 1.0)
                    continue
                issues.append(
                    {
                        "code": "TEMPLATE_STYLE_MISSING",
                        "semantic_role": role,
                        "candidate": semantic_candidate,
                        "expected_type": expected_type,
                        "mapping_source": "semantic_role_fallback",
                    }
                )
            else:
                issues.append({"code": "TEMPLATE_STYLE_MISSING", "semantic_role": role, "candidate": None})

        dependencies = collect_style_dependencies(catalog, [entry.style_id for entry, _, _ in chosen.values()])
        for role, (entry, source, confidence) in chosen.items():
            binding = StyleBinding(
                semantic_role=role,
                style_id=entry.style_id,
                style_name=entry.style_name,
                style_type=entry.style_type,
                template_uid=catalog.template_uid,
                template_hash=catalog.template_hash,
                binding_source=source,
                confidence=confidence,
                validation_status="valid",
                dependencies=tuple(dependencies.get(entry.style_id, [])),
            )
            binding.validate()
            bindings.append(binding)
        for role, spec in configured_fallbacks.items():
            binding = StyleBinding(
                semantic_role=role,
                style_id=str(spec["style_id"]),
                style_name=str(spec["style_name"]),
                style_type=str(spec.get("style_type", "paragraph")),
                template_uid=catalog.template_uid,
                template_hash=catalog.template_hash,
                binding_source="configured_fallback",
                confidence=1.0,
                validation_status="valid",
                fallback_style=spec,
            )
            binding.validate()
            bindings.append(binding)
        if issues and strict:
            raise TemplateBindingError("Template cannot bind every required semantic role.", details={"issues": issues})
        return {
            "schema_version": "style-bindings-v1",
            "template_uid": catalog.template_uid,
            "template_hash": catalog.template_hash,
            "bindings": [binding.to_dict() for binding in sorted(bindings, key=lambda item: item.semantic_role)],
            "required_roles": required,
            "required_role_count": len(required),
            "bound_role_count": len(bindings),
            "issues": issues,
            "status": "valid" if not issues else "review_required",
        }


def binding_index(payload: Dict[str, Any]) -> Dict[str, StyleBinding]:
    """Load and validate a style-bindings artifact."""

    output = {item["semantic_role"]: StyleBinding.from_dict(item) for item in payload.get("bindings", [])}
    for binding in output.values():
        binding.validate()
    return output


def _anchor_for_role(mapping: StyleAnchorMapping | None, role: str):
    if mapping is None:
        return None
    semantic_id = semantic_id_for_style_key(role)
    return mapping.anchors.get(role) or mapping.anchors.get(semantic_id or "")
