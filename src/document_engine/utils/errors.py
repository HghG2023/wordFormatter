from __future__ import annotations

from typing import Any, Dict


ERROR_CODES = {
    "INPUT_DOCX_INVALID",
    "SOURCE_REF_UNRESOLVED",
    "DECISION_SCHEMA_INVALID",
    "DECISION_REQUEST_HASH_MISMATCH",
    "AI_PROVIDER_UNAVAILABLE",
    "AI_PROVIDER_RESPONSE_INVALID",
    "TITLE_CONFLICT",
    "HEADING_HIERARCHY_INVALID",
    "CAPTION_BINDING_AMBIGUOUS",
    "TEMPLATE_STYLE_MISSING",
    "STYLE_DEPENDENCY_BROKEN",
    "RENDER_OPERATION_FAILED",
    "CONTENT_INTEGRITY_FAILED",
    "DOCX_PACKAGE_INVALID",
    "WORKSPACE_INVALID",
    "OUTPUT_CONFLICT",
    "UNSUPPORTED_INPUT",
    "UNSUPPORTED_PROFILE_FEATURE",
    "VALIDATION_ERROR",
}


class DocumentEngineError(RuntimeError):
    """Base error carrying a stable, auditable error code."""

    default_code = "VALIDATION_ERROR"
    default_category = "engine"

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        category: str | None = None,
        blocking: bool = True,
        details: Dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.code = code or self.default_code
        self.category = category or self.default_category
        self.blocking = blocking
        self.details = details or {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "code": self.code,
            "category": self.category,
            "message": self.message,
            "blocking": self.blocking,
            "details": self.details,
        }


class UnsupportedInputError(DocumentEngineError):
    """Raised when an input adapter cannot process a file."""

    default_code = "UNSUPPORTED_INPUT"
    default_category = "input"


class ValidationError(DocumentEngineError):
    """Raised when an intermediate artifact fails validation."""

    default_code = "VALIDATION_ERROR"


class InputDocxError(DocumentEngineError):
    """Raised when a DOCX package fails input validation."""

    default_code = "INPUT_DOCX_INVALID"
    default_category = "input"


class DecisionContractError(DocumentEngineError):
    """Raised for provider-neutral decision contract failures."""

    default_code = "DECISION_SCHEMA_INVALID"
    default_category = "provider"


class SourceReferenceError(DocumentEngineError):
    """Raised when a source object cannot be resolved safely."""

    default_code = "SOURCE_REF_UNRESOLVED"
    default_category = "render"


class TemplateBindingError(DocumentEngineError):
    """Raised when required semantic styles cannot be bound."""

    default_code = "TEMPLATE_STYLE_MISSING"
    default_category = "template"


class ContentIntegrityError(DocumentEngineError):
    """Raised when protected content changes unexpectedly."""

    default_code = "CONTENT_INTEGRITY_FAILED"
    default_category = "quality"

