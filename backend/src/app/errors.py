"""Domain and service errors, mapped to HTTP in one place (main.py).

No HTTPException in domain/ or services/ (backend-skeleton.md): a service
raises what went wrong, and the edge decides what status that is. The WS layer
maps the same errors to close codes.
"""

from __future__ import annotations


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code


class NotFound(AppError):
    # Also what a candidate gets for anything they do not own (FR-A-02): 404,
    # never 403, so existence is not disclosed.
    status_code = 404
    code = "not_found"


class Forbidden(AppError):
    status_code = 403
    code = "forbidden"


class Unauthorized(AppError):
    status_code = 401
    code = "unauthorized"


class Conflict(AppError):
    status_code = 409
    code = "conflict"


class Gone(AppError):
    # FR-C-04: an expired or revoked invite is 410.
    status_code = 410
    code = "gone"


class PayloadTooLarge(AppError):
    status_code = 413
    code = "payload_too_large"


class UnsupportedMediaType(AppError):
    status_code = 415
    code = "unsupported_media_type"


class Unprocessable(AppError):
    status_code = 422
    code = "unprocessable"


class TooManyRequests(AppError):
    status_code = 429
    code = "rate_limited"

    def __init__(self, message: str, *, retry_after: int = 30) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class ServiceUnavailable(AppError):
    # FR-D-13 / EC-C-01 (cap full) and EC-S-10 (provider key bad): 503 with a
    # retry hint, raised before any row is written or the invite is consumed.
    status_code = 503
    code = "unavailable"

    def __init__(self, message: str, *, retry_after: int = 30, code: str | None = None) -> None:
        super().__init__(message, code=code)
        self.retry_after = retry_after
