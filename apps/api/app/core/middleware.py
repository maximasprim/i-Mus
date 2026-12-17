import logging
import uuid

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

log = logging.getLogger("api")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Adds a request id and baseline security headers to every response."""

    async def dispatch(self, request: Request, call_next):
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if 0 < len(incoming) <= 64 and incoming.isascii() else uuid.uuid4().hex
        request.state.request_id = request_id
        try:
            response = await call_next(request)
        except Exception:
            # Path only, never the query string (it can hold one-time tokens) or the body.
            log.exception("unhandled error: %s %s request_id=%s", request.method, request.url.path, request_id)
            raise
        if response.status_code >= 500:
            log.error("server error %s: %s %s request_id=%s", response.status_code, request.method, request.url.path, request_id)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Cache-Control"] = response.headers.get("Cache-Control", "no-store")
        return response
