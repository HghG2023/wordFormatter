"""Context-aware, grapheme-safe micro typography for WordprocessingML."""

from .contracts import (
    MICRO_TYPOGRAPHY_SCHEMA_VERSION,
    CleanupFinding,
    ContextPath,
    MicroTypographyAnalysis,
    MicroTypographyPlan,
    ResolvedTextPolicy,
    TextAtom,
)

__all__ = [
    "MICRO_TYPOGRAPHY_SCHEMA_VERSION",
    "CleanupFinding",
    "ContextPath",
    "MicroTypographyAnalysis",
    "MicroTypographyAnalyzer",
    "MicroTypographyPlan",
    "MicroTypographyPlanner",
    "MicroTypographyService",
    "ResolvedTextPolicy",
    "TextAtom",
]


def __getattr__(name: str):
    # Keep refinement configuration importable while renderer modules are only
    # partially initialized; the executable services are loaded lazily.
    if name == "MicroTypographyAnalyzer":
        from .analyzer import MicroTypographyAnalyzer

        return MicroTypographyAnalyzer
    if name == "MicroTypographyPlanner":
        from .planner import MicroTypographyPlanner

        return MicroTypographyPlanner
    if name == "MicroTypographyService":
        from .service import MicroTypographyService

        return MicroTypographyService
    raise AttributeError(name)
