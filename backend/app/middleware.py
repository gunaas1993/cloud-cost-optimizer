"""Request ID, request log line, the 500 envelope, and the upload size check (R6.2, R6.6, N6).

These are plain ASGI middleware. RequestContextMiddleware is the outermost layer the app
adds. It catches unexpected errors itself so a 500 response carries the request ID too:
Starlette's own `Exception` handler runs outside every middleware, so its responses never
pass through here.
"""

import logging
import re
import uuid
from contextvars import ContextVar
from time import perf_counter

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.errors import envelope

HEADER = "X-Request-ID"
# A caller may pass its own ID to correlate logs. Anything that is not a short token is replaced.
VALID_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
access_log = logging.getLogger("cco.request")
error_log = logging.getLogger("cco.errors")


class RequestIdFilter(logging.Filter):
    """Adds the current request ID to every log record written while a request runs."""

    def filter(self, record: logging.LogRecord) -> bool:
        request_id = request_id_var.get()
        if request_id is not None and not hasattr(record, "request_id"):
            record.request_id = request_id
        return True


class RequestContextMiddleware:
    """Sets the request ID, logs one line per request, and turns crashes into a 500 envelope."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = dict(scope["headers"]).get(HEADER.lower().encode(), b"").decode("latin-1")
        request_id = incoming if VALID_ID.fullmatch(incoming) else uuid.uuid4().hex
        token = request_id_var.set(request_id)
        started = perf_counter()
        status = 500
        response_started = False
        logged = False

        def log_request() -> None:
            nonlocal logged
            if not logged:
                logged = True
                access_log.info(
                    "request",
                    extra={
                        "method": scope["method"],
                        "path": scope["path"],
                        "status": status,
                        "duration_ms": round((perf_counter() - started) * 1000, 1),
                    },
                )

        async def send_with_id(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status = message["status"]
                response_started = True
                MutableHeaders(scope=message)[HEADER] = request_id
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                # Log when the client has the response, before any background task runs.
                log_request()

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            error_log.exception("Unhandled error", extra={"path": scope["path"]})
            if response_started:
                raise
            response = envelope(500, "internal_error", "An unexpected error occurred.")
            await response(scope, receive, send_with_id)
        finally:
            log_request()
            request_id_var.reset(token)


class UploadSizeLimitMiddleware:
    """Rejects an upload with 413 from its Content-Length, before the body is read.

    The ingestion service still counts bytes, for uploads sent without a Content-Length.
    """

    # Room for the multipart boundaries and form fields around the file.
    MULTIPART_OVERHEAD = 1024 * 1024

    def __init__(self, app: ASGIApp, path: str, max_bytes: int) -> None:
        self.app = app
        self.path = path
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] == "POST" and scope["path"] == self.path:
            length = dict(scope["headers"]).get(b"content-length", b"")
            if length.isdigit() and int(length) > self.max_bytes + self.MULTIPART_OVERHEAD:
                response = envelope(
                    413,
                    "payload_too_large",
                    f"The file is larger than {self.max_bytes // (1024 * 1024)} MB.",
                    {"max_bytes": self.max_bytes},
                )
                await response(scope, receive, send)
                return
        await self.app(scope, receive, send)
