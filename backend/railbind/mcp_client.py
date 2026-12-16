"""Pinned HTTP client for a single MCP operation. Never replay a tool call."""
import asyncio
from contextlib import asynccontextmanager, suppress
import json
import re
from uuid import uuid4

import httpx
from pydantic import TypeAdapter

from .contracts import Fault, ToolName
from .models import pinned_ip
from .wire_json import decode
from .tls import trust_store

MODERN = "2026-07-28"
LEGACY = "2025-11-25"
PREFIX = "io.modelcontextprotocol/"
INFO = {"name": "RailBind", "version": "0.10.0"}
TOOL_NAME = TypeAdapter(ToolName)


def tool_definition(item):
    if not isinstance(item, dict):
        raise ValueError
    name = TOOL_NAME.validate_python(item.get("name"), strict=True)
    schema = item.get("inputSchema")
    description = item.get("description", "")
    if (not isinstance(schema, dict) or schema.get("type") != "object"
            or not isinstance(description, str) or len(description) > 4096
            or len(json.dumps(schema)) > 32000 or "x-mcp-header" in json.dumps(schema)):
        raise ValueError
    return {"name": name, "description": description, "inputSchema": schema}


def sanitize_result(result):
    if not isinstance(result, dict) or result.get("resultType", "complete") != "complete":
        raise Fault("UNSUPPORTED_TOOL_RESULT", 503)
    content = result.get("content")
    error = result.get("isError", False)
    if type(error) is not bool or not isinstance(content, list) or len(content) > 256:
        raise Fault("UNSUPPORTED_TOOL_RESULT", 503)
    clean = {"content": [], "isError": error}
    for block in content:
        if (not isinstance(block, dict) or block.get("type") != "text"
                or not isinstance(block.get("text"), str)):
            raise Fault("UNSUPPORTED_TOOL_RESULT", 503)
        clean["content"].append({"type": "text", "text": block["text"]})
    if "structuredContent" in result:
        if not isinstance(result["structuredContent"], dict):
            raise Fault("UNSUPPORTED_TOOL_RESULT", 503)
        clean["structuredContent"] = result["structuredContent"]
    if len(json.dumps(clean, ensure_ascii=False)) > 64000:
        raise Fault("UNSUPPORTED_TOOL_RESULT", 503)
    return clean


async def read_reply(response, request_id):
    if response.headers.get("content-encoding", "identity") != "identity":
        raise ValueError
    mime = response.headers.get("content-type", "").split(";")[0].lower().strip()
    if mime not in {"application/json", "text/event-stream"}:
        raise ValueError
    buffer = bytearray()
    total = 0
    async for chunk in response.aiter_bytes():
        total += len(chunk)
        if total > 2_000_000:
            raise ValueError
        buffer.extend(chunk)
        if mime == "text/event-stream":
            # Read bounded complete events, ignoring progress and keep-alive notifications.
            while match := re.search(rb"\r?\n\r?\n", buffer):
                event = bytes(buffer[:match.start()])
                del buffer[:match.end()]
                body = b"\n".join(line[5:].lstrip() for line in event.splitlines() if line.startswith(b"data:"))
                if not body:
                    continue
                message = decode(body)
                if isinstance(message, dict) and "method" in message and "id" not in message:
                    continue
                return unpack(message, request_id)
    return unpack(decode(buffer), request_id)


def unpack(message, request_id):
    if (not isinstance(message, dict) or message.get("jsonrpc") != "2.0"
            or message.get("id") != request_id or "error" in message
            or not isinstance(message.get("result"), dict)):
        raise ValueError
    return message["result"]


@asynccontextmanager
async def connection(server):
    pinned = pinned_ip(server)
    url = httpx.URL(server["url"])
    timeout = server["timeout"] / 1000
    headers = {"Accept-Encoding": "identity", "Host": url.netloc.decode("ascii"), "Accept": "application/json, text/event-stream"}
    modern = server["protocol"] == MODERN
    address = url.copy_with(host=pinned)
    extensions = {"sni_hostname": url.host}
    try:
        async with asyncio.timeout(timeout), httpx.AsyncClient(
            verify=trust_store(), timeout=timeout, follow_redirects=False, trust_env=False,
        ) as client:
            async def send(method, params):
                request_id = uuid4().hex
                extra = {}
                if modern:
                    params = {**params, "_meta": {
                        PREFIX + "protocolVersion": MODERN, PREFIX + "clientInfo": INFO,
                        PREFIX + "clientCapabilities": {},
                    }}
                    extra["Mcp-Method"] = method
                    if method == "tools/call":
                        extra["Mcp-Name"] = params["name"]
                body = {"jsonrpc": "2.0", "method": method, "params": params}
                if method != "notifications/initialized":
                    body["id"] = request_id
                async with client.stream("POST", address, json=body, headers={**headers, **extra},
                                         extensions=extensions) as response:
                    response.raise_for_status()
                    if method == "notifications/initialized":
                        return None
                    if method == "initialize" and (session := response.headers.get("mcp-session-id")):
                        if not re.fullmatch(r"[!-~]{1,512}", session):
                            raise ValueError
                        headers["Mcp-Session-Id"] = session
                    return await read_reply(response, request_id)

            if not modern:
                reply = await send("initialize", {"protocolVersion": LEGACY, "capabilities": {}, "clientInfo": INFO})
                if reply.get("protocolVersion") != LEGACY:
                    raise ValueError
            headers["MCP-Protocol-Version"] = server["protocol"]
            try:
                if not modern:
                    await send("notifications/initialized", {})
                yield send
            finally:
                if "Mcp-Session-Id" in headers:
                    with suppress(httpx.HTTPError, TimeoutError):
                        async with asyncio.timeout(1), client.stream("DELETE", address, headers=headers,
                                                                     extensions=extensions):
                            pass
    except (httpx.HTTPError, TimeoutError, ValueError, TypeError, RecursionError, OverflowError):
        raise Fault("MCP_UNAVAILABLE", 503) from None


async def discover(server):
    tools = {}
    params = {}
    async with connection(server) as send:
        for _ in range(16):
            page = await send("tools/list", params)
            if not isinstance(page.get("tools"), list):
                raise ValueError
            for raw in page["tools"]:
                tool = tool_definition(raw)
                if tool["name"] in tools or len(tools) >= 128:
                    raise ValueError
                tools[tool["name"]] = tool
            cursor = page.get("nextCursor")
            if cursor is None:
                break
            if not isinstance(cursor, str) or not 0 < len(cursor) <= 2048:
                raise ValueError
            params = {"cursor": cursor}
        else:
            raise ValueError
    if not tools:
        raise Fault("NO_MCP_TOOLS")
    return list(tools.values())


async def invoke(server, name, arguments):
    if server["profile"] == "local":
        return {"content": [{"type": "text", "text": "Sample result"}], "isError": False}
    async with connection(server) as send:
        result = await send("tools/call", {"name": name, "arguments": arguments})
        return sanitize_result(result)
