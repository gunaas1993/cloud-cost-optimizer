"""Request ID, request log line, and the 500 envelope (R6.2, R6.6, N6).

This is plain ASGI middleware, the outermost layer the app adds. It catches unexpected
errors itself so a 500 response carries the request ID too: Starlette's own
`Exception` handler runs outside every middleware, so its responses never pass through here.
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

        async def send_with_id(message: Message) -> None:
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                status = message["status"]
                response_started = True
                MutableHeaders(scope=message)[HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        except Exception:
            error_log.exception("Unhandled error", extra={"path": scope["path"]})
            if response_started:
                raise
            response = envelope(500, "internal_error", "An unexpected error occurred.")
            await response(scope, receive, send_with_id)
        finally:
            access_log.info(
                "request",
                extra={
                    "method": scope["method"],
                    "path": scope["path"],
                    "status": status,
                    "duration_ms": round((perf_counter() - started) * 1000, 1),
                },
            )
            request_id_var.reset(token)
