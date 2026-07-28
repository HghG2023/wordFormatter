"""Plan-driven, backend-neutral document refinement subsystem."""

from .config import RefinementConfig, resolve_refinement_config
from .contracts import NativeWordInventory, RefinementIntent, RefinementPlan, ReviewItem, TextSpan
from .orchestrator import RefinementOrchestrator

__all__ = [
    "NativeWordInventory",
    "RefinementConfig",
    "RefinementIntent",
    "RefinementOrchestrator",
    "RefinementPlan",
    "ReviewItem",
    "TextSpan",
    "resolve_refinement_config",
]
