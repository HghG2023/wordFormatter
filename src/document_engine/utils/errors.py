class DocumentEngineError(RuntimeError):
    """Base error for document-engine failures."""


class UnsupportedInputError(DocumentEngineError):
    """Raised when an input adapter cannot process a file."""


class ValidationError(DocumentEngineError):
    """Raised when an intermediate artifact fails validation."""

