class InputError(ValueError):
    """User-facing validation error (maps to HTTP 422)."""


class ProcessingError(RuntimeError):
    """Algorithm could not produce a result (maps to HTTP 422 with explanation)."""
