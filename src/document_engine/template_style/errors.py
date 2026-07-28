from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict


class TemplateStyleError(Exception):
    code = "TEMPLATE_STYLE_ERROR"

    def __init__(self, message: str, details: Dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}

    def to_issue(self, severity: str = "error") -> Dict[str, Any]:
        return {"severity": severity, "code": self.code, "message": self.message, "details": self.details}


class TemplateReadError(TemplateStyleError):
    code = "TEMPLATE_INVALID_DOCX"


class AnchorNotFoundError(TemplateStyleError):
    code = "ANCHOR_REQUIRED_MISSING"


class AnchorValidationError(TemplateStyleError):
    code = "ANCHOR_VALIDATION_FAILED"


class MappingConflictError(TemplateStyleError):
    code = "ANCHOR_CONFLICT"


class CopyModeUnsupportedError(TemplateStyleError):
    code = "COPY_MODE_UNSUPPORTED"


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    severity: str = "error"
    semantic_id: str | None = None
    details: Dict[str, Any] | None = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


ERROR_CODES = {
    "TEMPLATE_NOT_FOUND": "模板文件不存在",
    "TEMPLATE_INVALID_DOCX": "模板不是合法 docx",
    "TEMPLATE_MISSING_DOCUMENT_XML": "缺少 document.xml",
    "TEMPLATE_MISSING_STYLES_XML": "缺少 styles.xml",
    "ANCHOR_REQUIRED_MISSING": "必需锚点缺失",
    "ANCHOR_PARAGRAPH_NOT_FOUND": "段落锚点不存在",
    "ANCHOR_TABLE_NOT_FOUND": "表格锚点不存在",
    "ANCHOR_STYLE_REF_INVALID": "锚点样式引用无效",
    "ANCHOR_CONFLICT": "同一 semantic_id 存在冲突锚点",
    "ANCHOR_CONFIDENCE_LOW": "候选锚点置信度不足",
    "COPY_MODE_UNSUPPORTED": "复制模式不支持",
    "RENDER_ANCHOR_NOT_FOUND": "渲染阶段找不到锚点",
    "RENDER_COPY_FAILED": "格式复制失败",
    "JSON_STYLE_FALLBACK_FORBIDDEN": "禁止 JSON 样式降级",
}
