"""Gateway-facing, tools-only Streamable HTTP endpoint with explicit protocol translation."""
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import Field
from starlette.concurrency import run_in_threadpool

from .contracts import Fault, Route, Strict, ToolName
from .engine import Run
from .mcp_checks import tool_call
from .mcp_client import INFO, LEGACY, MODERN, PREFIX
from .wire_json import decode
from .runtime import Runtime
from .store import Store


class Call(Strict):
    name: ToolName
    arguments: dict = Field(default_factory=dict)


def error(key, code, message, status=400, trace=None):
    detail = {"code": code, "message": message}
    if code == -32022:
        detail["data"] = {"supportedVersions": [MODERN, LEGACY]}
    headers = {"Cache-Control": "no-store"}
    if trace:
        headers["X-Trace-Id"] = trace
    return JSONResponse({"jsonrpc": "2.0", "id": key, "error": detail}, status_code=status, headers=headers)


def handle_version(request, method, params, key):
    headers = request.headers
    metadata = params.pop("_meta", {})
    if not isinstance(metadata, dict):
        return error(key, -32602, "Invalid metadata")
    protocol = headers.get("mcp-protocol-version")
    version = metadata.get(PREFIX + "protocolVersion")
    if protocol == MODERN or method == "server/discover" or version is not None:
        if version is None or not isinstance(metadata.get(PREFIX + "clientCapabilities"), dict):
            return error(key, -32602, "Missing protocol metadata")
        required = {"mcp-protocol-version": version, "mcp-method": method}
        if method == "tools/call":
            required["mcp-name"] = params.get("name")
        if any(headers.getlist(k) != [v] for k, v in required.items()):
            return error(key, -32020, "Header mismatch")
        if version != MODERN:
            return error(key, -32022, "Unsupported protocol version")
        return MODERN

    if protocol not in (LEGACY, None) or (not protocol and method != "initialize"):
        return error(key, -32022, "Unsupported protocol version")
    return LEGACY


async def dispatch(request, target, plan, rev, store):
    try:
        body = decode(await request.body())
    except (ValueError, RecursionError, OverflowError):
        return error(None, -32700, "Parse error")
    if (not isinstance(body, dict) or body.get("jsonrpc") != "2.0"
            or not isinstance(body.get("method"), str)
            or set(body) - {"jsonrpc", "method", "params", "id"}):
        return error(None, -32600, "Invalid request")
    method, key, params = body["method"], body.get("id"), body.get("params", {})
    if not isinstance(params, dict):
        return error(None, -32602, "Invalid parameters")
    if method != "notifications/initialized" and (type(key) not in (str, int) or len(str(key)) > 256):
        return error(None, -32600, "Invalid request ID")

    protocol = handle_version(request, method, params, key)
    if isinstance(protocol, Response):
        return protocol
    modern = protocol == MODERN
    trace = None
    if method == "initialize" and not modern:
        if params.get("protocolVersion") != LEGACY:
            return error(key, -32022, "Unsupported protocol version")
        result = {"protocolVersion": LEGACY, "capabilities": {"tools": {}}, "serverInfo": INFO}
    elif method == "notifications/initialized" and not modern and "id" not in body:
        return Response(status_code=202)
    elif method == "server/discover" and modern:
        result = {"supportedVersions": [MODERN, LEGACY], "capabilities": {"tools": {}}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        if params:
            return error(key, -32602, "Unexpected parameters")
        result = {"tools": plan["guarded"]["tools"]}
    elif method == "tools/call":
        try:
            call = Call.model_validate(params)
        except ValueError:
            return error(key, -32602, "Invalid tool call")
        run = Run(target, plan, "mcp")
        run.event["revision"] = rev
        trace = run.event["trace_id"]
        try:
            result = await run.execute(tool_call(run, call.name, call.arguments, store=store), store)
        except Fault as exc:
            if exc.status == 422:
                return error(key, -32602, exc.code, 400, trace)
            return error(key, -32603, "Tool or mandatory check unavailable", 503, trace)
        if result is None:
            result = {"isError": True, "content": [{"type": "text", "text": "Policy blocked this request or result."}]}
        if modern:
            result["resultType"] = "complete"
    else:
        return error(key, -32601, "Method not supported", 404)
    if modern:
        result["_meta"] = {PREFIX + "serverInfo": INFO}
    headers = {"Cache-Control": "no-store"}
    if trace:
        headers["X-Trace-Id"] = trace
    return JSONResponse({"jsonrpc": "2.0", "id": key, "result": result}, headers=headers)


def mcp_router(runtime: Runtime, store: Store):
    router = APIRouter(prefix="/v1", tags=["MCP"])

    @router.post("/mcp/{target}", description="Tools-only MCP over Streamable HTTP. Returns JSON-RPC 2.0.",
                 openapi_extra={"requestBody": {"required": True, "content": {"application/json": {
                     "schema": {"type": "object", "required": ["jsonrpc", "method"],
                                "properties": {"jsonrpc": {"const": "2.0"}, "method": {"type": "string"},
                                               "params": {"type": "object"}, "id": {}}}}}}})
    async def mcp(target: Route, request: Request):
        revision, routes = await run_in_threadpool(runtime.snapshot)
        if target not in routes or routes[target][0] != "MCP":
            raise Fault("UNKNOWN_TARGET", 404)
        return await dispatch(request, target, routes[target][1], revision, store)

    return router
