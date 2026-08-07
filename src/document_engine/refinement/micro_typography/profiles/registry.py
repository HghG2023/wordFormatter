from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping


class ProfileRegistry:
    def __init__(self, profiles: Mapping[str, Mapping[str, Any]] | None = None) -> None:
        self._profiles = {str(key): deepcopy(dict(value)) for key, value in (profiles or {}).items()}
        self._validate_cycles()

    def resolve(self, name: str) -> dict[str, Any]:
        if name not in self._profiles:
            raise KeyError(f"Unknown micro-typography profile: {name}")
        return self._resolve(name, ())

    def _resolve(self, name: str, stack: tuple[str, ...]) -> dict[str, Any]:
        if name in stack:
            raise ValueError(f"Profile inheritance cycle: {' -> '.join(stack + (name,))}")
        value = deepcopy(self._profiles[name])
        parent = value.pop("extends", None)
        if not parent:
            return value
        from .merger import merge_profiles

        return merge_profiles(self._resolve(str(parent), stack + (name,)), value)

    def _validate_cycles(self) -> None:
        for name in self._profiles:
            self._resolve(name, ())
