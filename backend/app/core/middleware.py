"""Pure-ASGI request context middleware.

Responsibilities:
  * assign / propagate a request ID (X-Request-ID) and bind it to the log context
  * emit one structured access-log line per request
  * add baseline security headers
  * convert any unhandled exception into a safe 500 envelope (trace is logged
    server-side only, never sent to the client)
"""
import json
import logging
import re
import time
import uuid

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.exceptions import error_envelope
from app.core.logging import request_id_ctx

access_logger = logging.getLogger("spin_speak.access")
error_logger = logging.getLogger("spin_speak.errors")

_SAFE_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp, *, hsts: bool = False):
        self.app = app
        self.hsts = hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode("latin-1")
        request_id = incoming if _SAFE_REQUEST_ID.match(incoming) else uuid.uuid4().hex
        request_id_ctx.set(request_id)

        started = time.perf_counter()
        status_code = 500
        response_started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                response_started = True
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                if self.hsts:
                    headers.setdefault(
                        "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
                    )
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            error_logger.exception(
                "Unhandled error", extra={"ctx": {"method": scope["method"], "path": scope["path"]}}
            )
            if response_started:
                raise
            body = json.dumps(
                error_envelope("internal_error", "An internal error occurred")
            ).encode()
            await send_wrapper({
                "type": "http.response.start",
                "status": 500,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            })
            await send_wrapper({"type": "http.response.body", "body": body})
        finally:
            access_logger.info(
                "request",
                extra={"ctx": {
                    "method": scope["method"],
                    "path": scope["path"],  # path only: query strings are not logged
                    "status": status_code,
                    "duration_ms": round((time.perf_counter() - started) * 1000, 2),
                    "client": (scope.get("client") or ("unknown",))[0],
                }},
            )
