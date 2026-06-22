from pathlib import Path
from typing import Any, Dict, Iterable, List

from .operation_executor import execute_operation, target_for_operation
from .plan_loader import load_render_plan
from .render_report import RenderReport, write_render_errors, write_render_report
from .source_index import build_source_index
from .word_session import WordSession


class InPlaceWordRenderer:
    def render(
        self,
        render_doc: Dict[str, Any],
        input_docx: str,
        output_docx: str,
        report_path: str = None,
        errors_path: str = None,
    ) -> Path:
        report = RenderReport()
        output_path = Path(output_docx)

        try:
            with WordSession(input_docx, output_docx) as session:
                source_index = build_source_index(session.doc, render_doc)
                context = {
                    "doc": session.doc,
                    "session": session,
                    "max_image_width_points": _max_content_width_points(session.doc),
                }
                for node in _iter_render_nodes(render_doc):
                    self._render_node(node, source_index, context, report)
                for operation in render_doc.get("operations", []):
                    target = target_for_operation(operation, source_index)
                    report.record_operation(execute_operation(operation, target, context))
                session.save()
        finally:
            if report_path:
                write_render_report(report, report_path)
            if errors_path:
                write_render_errors(report, errors_path)

        return output_path

    def _render_node(self, node: Dict[str, Any], source_index, context: Dict[str, Any], report: RenderReport) -> None:
        report.total_nodes += 1
        failed_before = report.failed_operations
        operations = node.get("operations", [])
        if not operations:
            report.skipped_nodes += 1
            return
        for operation in operations:
            target = target_for_operation(operation, source_index)
            result = execute_operation(operation, target, context)
            report.record_operation(result)
        if report.failed_operations > failed_before:
            report.failed_nodes += 1
        else:
            report.succeeded_nodes += 1


def render_to_docx(
    render_json_path: str,
    input_docx: str,
    output_docx: str,
    mode: str = "inplace",
    report_path: str = None,
    errors_path: str = None,
) -> Path:
    if mode != "inplace":
        raise NotImplementedError("Only inplace Word rendering is implemented.")
    render_doc = load_render_plan(render_json_path)
    return InPlaceWordRenderer().render(render_doc, input_docx, output_docx, report_path, errors_path)


def _iter_render_nodes(render_doc: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
    for section in render_doc.get("sections", []):
        for node in section.get("body", []):
            yield from _iter_node(node)


def _iter_node(node: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
    yield node
    for child in node.get("children", []):
        yield from _iter_node(child)


def _max_content_width_points(doc: Any) -> float:
    try:
        setup = doc.PageSetup
        return float(setup.PageWidth - setup.LeftMargin - setup.RightMargin)
    except Exception:
        return 460.0
