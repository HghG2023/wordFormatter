import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class OperationResult:
    op: str
    node_id: Optional[str]
    status: str
    message: str = ""


@dataclass
class RenderReport:
    started_at: float = field(default_factory=time.time)
    finished_at: Optional[float] = None
    total_nodes: int = 0
    succeeded_nodes: int = 0
    failed_nodes: int = 0
    skipped_nodes: int = 0
    total_operations: int = 0
    succeeded_operations: int = 0
    skipped_operations: int = 0
    failed_operations: int = 0
    errors: List[Dict[str, Any]] = field(default_factory=list)
    operation_results: List[OperationResult] = field(default_factory=list)

    def finish(self) -> None:
        self.finished_at = time.time()

    def record_operation(self, result: OperationResult) -> None:
        self.total_operations += 1
        self.operation_results.append(result)
        if result.status == "success":
            self.succeeded_operations += 1
        elif result.status == "skipped":
            self.skipped_operations += 1
        else:
            self.failed_operations += 1
            self.errors.append(asdict(result))

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        end = self.finished_at if self.finished_at is not None else time.time()
        data["elapsed_seconds"] = round(end - self.started_at, 3)
        data["operation_results"] = [asdict(r) for r in self.operation_results]
        return data


def write_render_report(report: RenderReport, output_path: str) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    report.finish()
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report.to_dict(), f, indent=2, ensure_ascii=False)
    return path


def write_render_errors(report: RenderReport, output_path: str) -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(report.errors, f, indent=2, ensure_ascii=False)
    return path
