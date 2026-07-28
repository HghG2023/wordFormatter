from __future__ import annotations

import json
import os
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Type, TypeVar

T = TypeVar("T")


def _default(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"Object is not JSON serializable: {type(value)!r}")


def to_json_file(data: Any, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.writing")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True, default=_default), encoding="utf-8")
    os.replace(temporary, target)
    return target


def from_json_file(path: str | Path, model: Type[T] | None = None) -> Any:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if model is None:
        return data
    if hasattr(model, "from_dict"):
        return model.from_dict(data)
    return model(**data)

