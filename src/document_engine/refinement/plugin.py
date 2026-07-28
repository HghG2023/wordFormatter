from __future__ import annotations

from typing import Protocol

from .context import RefinementContext
from .contracts import FeatureFindings, FeaturePlan, ReviewItem


class RefinementPlugin(Protocol):
    name: str
    depends_on: tuple[str, ...]
    capabilities: frozenset[str]

    def analyze(self, context: RefinementContext) -> FeatureFindings:
        ...

    def plan(self, context: RefinementContext, findings: FeatureFindings) -> FeaturePlan:
        ...

    def validate(self, context: RefinementContext, plan: FeaturePlan) -> list[ReviewItem]:
        ...
