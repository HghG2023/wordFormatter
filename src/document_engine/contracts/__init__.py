"""Stable, provider-neutral contracts for the document compiler."""

from .decision import (
    DecisionProviderInfo,
    ResolvedDecision,
    StructureDecision,
    StructureDecisionRequest,
    StructureDecisionResponse,
)
from .semantic_roles import ROLE_REGISTRY, SemanticRoleDefinition, get_role
from .source_reference import SourceReference, source_id_of
from .style_binding import StyleBinding

__all__ = [
    "DecisionProviderInfo",
    "ResolvedDecision",
    "ROLE_REGISTRY",
    "SemanticRoleDefinition",
    "SourceReference",
    "StructureDecision",
    "StructureDecisionRequest",
    "StructureDecisionResponse",
    "StyleBinding",
    "get_role",
    "source_id_of",
]
