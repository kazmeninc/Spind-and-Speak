"""Structured JSON logging with request-ID correlation and secret scrubbing."""
import contextvars
import json
import logging
import sys
import traceback
from datetime import datetime, timezone

request_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)

# Keys whose values must never reach the logs.
SENSITIVE_KEYS = frozenset({
    "password", "new_password", "current_password", "hashed_password",
    "refresh_token", "access_token", "token", "token_hash", "authorization",
    "jwt_secret", "secret", "database_url",
})


def scrub(data: dict) -> dict:
    return {
        k: ("[REDACTED]" if k.lower() in SENSITIVE_KEYS else v) for k, v in data.items()
    }


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        rid = request_id_ctx.get()
        if rid:
            payload["request_id"] = rid
        ctx = getattr(record, "ctx", None)
        if isinstance(ctx, dict):
            payload.update(scrub(ctx))
        if record.exc_info and record.exc_info[0]:
            payload["exc_type"] = record.exc_info[0].__name__
            payload["traceback"] = "".join(traceback.format_exception(*record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(debug: bool = False) -> None:
    root = logging.getLogger()
    root.handlers.clear()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    root.setLevel(logging.DEBUG if debug else logging.INFO)
    # SQL statements/bind parameters are never logged (they contain hashes).
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
    # Replaced by our own structured access log.
    logging.getLogger("uvicorn.access").disabled = True


logger = logging.getLogger("spin_speak")
