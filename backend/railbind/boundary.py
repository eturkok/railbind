"""Shared request validation and content-free operational telemetry."""
import json
import logging
from time import perf_counter

from starlette.requests import ClientDisconnect

from .contracts import Fault
from .wire_json import decode

logger = logging.getLogger("uvicorn.error")
MAX_JSON = 1_000_000
MAX_TRIAL = 7_500_000


async def validate_payload(request, origin):
    """Bound the bytes actually consumed and use the same body for downstream validation."""
    if request.method != "POST":
        return
    headers = request.headers
    if len(headers.getlist("content-type")) != 1 or (
        headers["content-type"].partition(";")[0].strip().lower() != "application/json"
        or headers.get("content-encoding", "identity").lower() != "identity"
    ):
        raise Fault("JSON_REQUIRED", 415)
    size = headers.get("content-length", "")
    limit = MAX_TRIAL if request.url.path in ("/api/test", "/v1/documents/chat") else MAX_JSON
    if (len(headers.getlist("content-length")) != 1 or "transfer-encoding" in headers
            or not size.isascii() or not size.isdecimal() or len(size) > 8 or int(size) > limit):
        raise Fault("INVALID_SIZE", 413)
    if "origin" in headers and (len(headers.getlist("origin")) != 1 or
            headers["origin"] != (origin or str(request.base_url).rstrip("/"))):
        raise Fault("ORIGIN_DENIED", 403)
    body = bytearray()
    try:
        async for part in request.stream():
            if len(body) + len(part) > int(size):
                raise Fault("INVALID_SIZE", 413)
            body.extend(part)
        if len(body) != int(size):
            raise Fault("INVALID_SIZE", 413)
        # The MCP adapter handles the same decoder with JSON-RPC error framing.
        if not request.url.path.startswith("/v1/mcp/"):
            decode(body)
    except (ClientDisconnect, ValueError, RecursionError, OverflowError):
        raise Fault("INVALID_REQUEST", 422) from None
    return bytes(body)


def access_record(scope, request_id, status, started, mode, site=None):
    route = scope.get("route")
    # Never log the raw path, query string, payload, errors or identity-bearing headers.
    record = {
        "event": "http", "mode": mode, "request_id": request_id,
        "route": getattr(route, "path", "unmatched"), "status": status,
        "duration_ms": round((perf_counter() - started) * 1000, 2),
    }
    if site:
        record["site"] = site.name
    logger.info(json.dumps(record, separators=(",", ":")))


class ValidatedRequests:
    """Replay an already bounded request exactly once through the public ASGI interface."""

    def __init__(self, app, origin, failure):
        self.app, self.origin, self.failure = app, origin, failure

    async def __call__(self, scope, receive, send):
        from starlette.requests import Request

        if scope["type"] != "http" or scope["method"] != "POST":
            await self.app(scope, receive, send)
            return
        try:
            body = await validate_payload(Request(scope, receive), self.origin)
        except Fault as exc:
            await self.failure(exc.code, exc.status)(scope, receive, send)
            return
        delivered = False

        async def replay():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)
