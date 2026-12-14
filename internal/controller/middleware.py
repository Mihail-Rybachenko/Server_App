import logging
import json
from contextvars import ContextVar
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from starlette.requests import Request


request_id_context = ContextVar("request_id", default="-")
_original_factory = logging.getLogRecordFactory()


def _record_factory(*args, **kwargs):
    record = _original_factory(*args, **kwargs)
    record.request_id = request_id_context.get()
    return record


logging.setLogRecordFactory(_record_factory)
logger = logging.getLogger(__name__)


class RequestLogFormatter(logging.Formatter):
    def format(self, record):
        if hasattr(record, "access_event"):
            return json.dumps({
                "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
                "level": record.levelname, "event": "http_request",
                **record.access_event,
            }, ensure_ascii=False)
        text = super().format(record)
        prefix = f"[requestId={record.request_id}] "
        return "\n".join(prefix + line for line in text.splitlines())


def configure_request_logging():
    root = logging.getLogger()
    if not root.handlers:
        root.addHandler(logging.StreamHandler())
    root.setLevel(logging.INFO)
    formatter = RequestLogFormatter("%(levelname)s %(name)s: %(message)s")
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
        for handler in logging.getLogger(name).handlers:
            handler.setFormatter(formatter)


class RequestIdMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        from internal.controller.errors import internal_error

        # Generate our own identifier, independent of untrusted client headers.
        request_id = str(uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        token = request_id_context.set(request_id)
        started_at = perf_counter()
        started = False
        status = 500

        async def send_with_id(message):
            nonlocal started, status
            if message["type"] == "http.response.start":
                started = True
                status = message["status"]
                headers = [(key, value) for key, value in message.get("headers", [])
                           if key.lower() != b"x-request-id"]
                headers.append((b"x-request-id", request_id.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        try:
            try:
                await self.app(scope, receive, send_with_id)
            except Exception as error:
                if started:
                    logger.exception("Ошибка после начала ответа")
                    raise
                response = internal_error(Request(scope), error)
                await response(scope, receive, send_with_id)
        finally:
            actor = scope["state"].get("actor")
            # Route templates avoid logging user-supplied path values or query secrets.
            path = getattr(scope.get("route"), "path", "<unmatched>")
            logger.info("HTTP request", extra={"access_event": {
                "requestId": request_id, "method": scope["method"], "path": path,
                "status": status, "durationMs": round((perf_counter() - started_at) * 1000, 3),
                "userId": str(actor.user_id) if actor else None,
            }})
            request_id_context.reset(token)
