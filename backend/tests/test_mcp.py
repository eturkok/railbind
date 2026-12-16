"""Exercise both wire formats, pinned tool selection and the MCP/LLM isolation boundary."""
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from railbind import mcp_client, models
from railbind.api import create_app
from railbind.mcp_client import LEGACY, MODERN, PREFIX

ROUTE = "/v1/mcp/operations-tools"
BINDING = {"guardian": "guardian-demo", "guarded": "mcp-demo", "tool_guardrails": {},
           "policies": ["base@1"]}
URL = "https://operations.example.org/mcp"
SERVER = {"url": URL, "name": "Operations", "id": "ops"}
DEFINITION = {"name": "search_documents", "description": "Search",
              "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}}}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "test.db")) as app:
        yield app


def request(client, method, params=None, protocol=MODERN, route=ROUTE, headers=None):
    params = dict(params or {})
    extra = {"MCP-Protocol-Version": protocol}
    if protocol == MODERN:
        params["_meta"] = {PREFIX + "protocolVersion": MODERN, PREFIX + "clientCapabilities": {}}
        extra["Mcp-Method"] = method
        if method == "tools/call":
            extra["Mcp-Name"] = params["name"]
    body = {"jsonrpc": "2.0", "method": method, "params": params}
    if method != "notifications/initialized":
        body["id"] = "client-9"
    return client.post(route, headers={**extra, **(headers or {})}, json=body)


def call(client, value="Hello", tool="search_documents", **options):
    return request(client, "tools/call", {"name": tool, "arguments": {"query": value}}, **options)


def state(client):
    return client.get("/api/state").json()


def action(client, kind, status=200, **values):
    result = client.post("/api/action", json={
        "kind": kind, "revision": state(client)["catalog"]["revision"], **values,
    })
    assert result.status_code == status, result.text
    return result.json()


def test_same_guardrail_for_llm_and_mcp_and_rollback(client):
    action(client, "guardrail", family="common", name="Common", policies=["base@1"])
    shared = {"guardian": "guardian-demo", "guardrail": "common@1"}
    action(client, "bind", target="staff-chat", binding={**shared, "guarded": "assistant-demo"})
    action(client, "guardrail", family="privacy-guard", name="Privacy", policies=["privacy@1"])
    b = {**shared, "guarded": "mcp-demo", "tool_guardrails": {"get_status": "privacy-guard@1"}}
    catalog = action(client, "bind", target="operations-tools", binding=b)
    assert catalog["targets"][0]["active"]["guardrail"] == catalog["targets"][-1]["active"]["guardrail"]
    tools = request(client, "tools/list").json()["result"]["tools"]
    assert {t["name"] for t in tools} == {"search_documents", "get_status"}
    for tool, scope, ref, policy in [
        ("search_documents", "route", "common@1", "base@1"),
        ("get_status", "tool", "privacy-guard@1", "privacy@1"),
    ]:
        assert call(client, tool=tool).status_code == 200
        event = state(client)["events"][0]
        assert event["guardrail"] == ref and event["policy_scope"] == scope
        assert event["policy_versions"] == [policy]
    action(client, "rollback", target="operations-tools")
    assert call(client, tool="get_status").status_code == 200
    assert state(client)["events"][0]["policy_scope"] == "route"
    body = {"model": "staff-chat", "messages": [{"role": "user", "content": "Hello"}]}
    assert client.post("/v1/chat/completions", json=body).status_code == 200
    assert client.post("/v1/chat/completions", json={**body, "model": "operations-tools"}).status_code == 422
    assert request(client, "tools/list", route="/v1/mcp/staff-chat").status_code == 404


def test_discovery_and_protocol_headers(client):
    result = request(client, "server/discover").json()["result"]
    assert result["capabilities"] == {"tools": {}} and MODERN in result["supportedVersions"]
    assert request(client, "initialize", {"protocolVersion": LEGACY}, LEGACY).json()["result"]["protocolVersion"] == LEGACY
    assert request(client, "notifications/initialized", protocol=LEGACY).status_code == 202
    assert "resultType" not in call(client, protocol=LEGACY).json()["result"]
    assert call(client).json()["result"]["resultType"] == "complete"
    assert call(client, headers={"Mcp-Name": "other"}).json()["error"]["code"] == -32020
    assert request(client, "tools/list", headers={"Mcp-Method": "ping"}).status_code == 400
    assert request(client, "resources/read").json()["error"]["code"] == -32601
    assert client.post(ROUTE, json=[{}]).status_code == 400
    assert client.post(ROUTE, json={"jsonrpc": "2.0", "method": "tools/list", "id": 2},
                       headers={"MCP-Protocol-Version": MODERN}).json()["error"]["code"] == -32602
    assert client.get(ROUTE).status_code == 405


def test_argument_blocks_never_invoke_tool(client, monkeypatch):
    async def forbidden(*args):
        pytest.fail("Cannot reach MCP")

    monkeypatch.setattr(mcp_client, "invoke", forbidden)
    response = call(client, {"records": [{"email": "sensitive@example.org"}]})
    assert response.json()["result"]["isError"] is True
    event = state(client)["events"][0]
    assert event["reason_codes"] == ["EMAIL_FOUND"] and event["tool_called"] is False
    assert event["trace_id"] == response.headers["X-Trace-Id"]
    assert "sensitive@example.org" not in response.text + str(event)
    assert request(client, "tools/call", {"name": "get_status", "arguments": []}).status_code == 400


@pytest.mark.parametrize("payload", [
    {"content": [{"type": "text", "text": "[SECRET] hidden"}]},
    {"content": [], "structuredContent": {"contact": "hidden@example.org"}},
    {"content": [{"type": "text", "text": "hidden@example.org"}], "isError": True},
])
def test_check_all_returned_fields_and_withhold_unsafe_result(client, monkeypatch, payload):
    async def invoke(*args):
        return mcp_client.sanitize_result(payload)

    monkeypatch.setattr(mcp_client, "invoke", invoke)
    response = call(client)
    assert response.json()["result"]["isError"]
    event = state(client)["events"][0]
    assert event["tool_called"] and not event["model_called"] and event["decision"] == "block"
    assert "hidden" not in response.text + str(event)


def test_guardian_receives_tool_arguments_and_response(client, monkeypatch):
    requests = []

    async def judge(profile, body):
        system, user = body["messages"]
        packet = json.loads(user["content"])
        if "decisions" in system["content"]:
            requests.append((packet["stage"], json.loads(packet["text"])))
            reply = {"decisions": [{"id": "policy@1", "violation": packet["stage"] == "context"}]}
        else:
            reply = {"label": "safe"}
        return {"choices": [{"message": {"role": "assistant", "content": json.dumps(reply)}}]}

    monkeypatch.setattr(models, "post", judge)
    action(client, "model", model={"id": "judge", "name": "Judge", "role": "Guardian", "profile": "json-chat",
            "model": "test", "url": "https://example.invalid", "timeout": 3000})
    action(client, "policy", family="policy", name="Tool policy", instruction={
        "text": "Flag private data in the result.", "stages": ["input", "context", "output"], "action": "block"})
    action(client, "bind", target="operations-tools", binding={
        **BINDING, "policies": ["policy@1"], "guardian": "judge"})
    response = call(client)
    assert response.json()["result"]["isError"] is True
    assert requests[0] == ("input", {"name": "search_documents", "arguments": {"query": "Hello"}})
    assert len(requests) == 2 and requests[1][0] == "context"
    event = state(client)["events"][0]
    assert event["steps"][-1]["stage"] == "context" and event["reason_codes"] == ["POLICY:policy@1"]


def test_dry_run_never_executes_either_tool(client, monkeypatch):
    async def trap(*args):
        pytest.fail("No tool invocation during preview")

    monkeypatch.setattr(mcp_client, "invoke", trap)
    trial = {"target": "operations-tools", "tool": "search_documents", "text": '{"query":"hi"}',
             "sample_result": "[SECRET] demo", "revision": 1, "candidate": {**BINDING, "policies": ["privacy@1"]}}
    result = client.post("/api/test", json=trial).json()
    assert [row["event"]["decision"] for row in result] == ["block", "allow"]
    assert result[0]["answer"] is None
    assert all(r["event"]["simulation"] and not r["event"]["tool_called"] for r in result)
    for fields in ({"text": "[]"}, {"sample_result": None}, {"use_source": True}, {"target": "staff-chat"}):
        assert client.post("/api/test", json={**trial, **fields}).status_code == 422


@pytest.mark.parametrize("change", [
    {"tools": []}, {"tool_guardrails": None}, {"tool_guardrails": {"unknown": "missing@1"}},
    {"tool_guardrails": {"get_status": "missing@1"}}, {"guarded": "assistant-demo"},
    {"policies": ["document@1"]},
])
def test_invalid_scopes_never_change_routes(client, change):
    action(client, "bind", 422, target="operations-tools", binding={**BINDING, **change})
    action(client, "batch", 422, targets=["operations-tools", "staff-chat"], binding=BINDING)
    assert state(client)["catalog"]["revision"] == 1


def test_runtime_does_not_authenticate_or_interpret_roles(tmp_path):
    with TestClient(create_app(tmp_path / "gateway.db", "runtime")) as api:
        assert call(api).status_code == 200
        headers = {"Authorization": "Bearer ignored", "X-Roles":"guest"}
        assert call(api, headers=headers).status_code == 200
        assert call(api, headers={"Origin": "https://other.example.org"}).status_code == 403


def fake_http(monkeypatch, responder):
    original = httpx.AsyncClient
    monkeypatch.setenv("RB_ENDPOINTS", json.dumps({URL: {
        "ip": "192.0.2.21", "profiles": ["mcp"]}}))
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(responder), **kw))


@pytest.mark.parametrize("version", [MODERN, LEGACY])
def test_pinned_upstream_discovery_and_single_execution(client, monkeypatch, version):
    seen = []

    def respond(req):
        assert not {"authorization", "cookie", "x-roles"} & set(req.headers.keys())
        assert req.headers["host"] == "operations.example.org" and req.url.host == "192.0.2.21"
        if req.method == "DELETE":
            assert req.headers["mcp-session-id"] == "session"
            seen.append("close")
            return httpx.Response(204)
        body = json.loads(req.content)
        method = body["method"]
        seen.append(method)
        headers = {}
        if version == MODERN:
            assert req.headers["mcp-method"] == method
            assert body["params"]["_meta"][PREFIX + "protocolVersion"] == MODERN
        elif method != "initialize":
            assert req.headers["mcp-session-id"] == "session"
        if method == "initialize":
            result = {"protocolVersion": LEGACY}
            headers["Mcp-Session-Id"] = "session"
        elif method == "notifications/initialized":
            return httpx.Response(202)
        elif method == "tools/list":
            result = {"tools": [DEFINITION]}
        else:
            assert body["params"]["arguments"] == {"query": "Hello"}
            if version == MODERN:
                assert req.headers["mcp-name"] == "search_documents"
            result = {"content": [{"type": "text", "text": "OK"}], "_meta": {"private": "omit"}}
            message = json.dumps({"jsonrpc": "2.0", "id": body["id"], "result": result})
            return httpx.Response(200, text="data: " + message + "\n\n", headers={"content-type": "text/event-stream"})
        return httpx.Response(200, headers=headers, json={"jsonrpc": "2.0", "id": body["id"], "result": result})

    fake_http(monkeypatch, respond)
    catalog = action(client, "mcp", server={**SERVER, "protocol": version})
    assert seen.count("tools/list") == 1 and "tools/call" not in seen
    assert catalog["mcp_servers"][-1]["tools"] == [DEFINITION]
    action(client, "bind", target="operations-tools", binding={**BINDING, "guarded": "ops"})
    res = call(client, headers={"Authorization":"Bearer server-token", "Cookie":"sid=s", "X-Roles":"user"})
    assert res.json()["result"]["content"][0]["text"] == "OK"
    assert "omit" not in res.text and "server-token" not in str(state(client))
    assert seen.count("tools/call") == 1
    if version == LEGACY:
        assert seen.count("close") == seen.count("initialize") == 2


def test_no_unconfigured_endpoint_or_spoofed_discovery(client, monkeypatch):
    action(client, "mcp", 422, server=SERVER)
    action(client, "mcp", 422, server={**SERVER, "tools": [DEFINITION]})
    fake_http(monkeypatch, lambda req: httpx.Response(307, headers={"location": "https://other.example.org"}))
    action(client, "mcp", 503, server=SERVER)
    assert state(client)["catalog"]["revision"] == 1


def test_unknown_result_types_and_ambiguous_json_are_rejected():
    for value in ({"content": [{"type": "image"}]}, {"content": [], "resultType": "input_required"}):
        with pytest.raises(mcp_client.Fault, match="UNSUPPORTED_TOOL_RESULT"):
            mcp_client.sanitize_result(value)
    with pytest.raises(ValueError):
        mcp_client.decode('{"query":"one","query":"two"}')


def test_written_policy_examples_transfer_to_single_tool_argument(client):
    action(client, "policy", family="sample", name="Demo", instruction={
        "stages": ["input"], "action": "block", "text": "Block a private request.",
        "allow_example": "Public", "block_example": "Private"})
    action(client, "bind", target="operations-tools", binding={**BINDING, "policies": ["sample@1"]})
    assert call(client, "Private").json()["result"]["isError"]
    assert not call(client, "Public").json()["result"]["isError"]
    assert call(client, {"query": "Public", "other": "Extra"}).status_code == 400


def test_secret_in_structured_output_is_filtered(client, monkeypatch):
    async def invoke(*args):
        return {"content": [], "structuredContent": {"api_key": "fictional"}, "isError": False}

    monkeypatch.setattr(mcp_client, "invoke", invoke)
    res = call(client, headers={"Authorization":"Bearer server-token", "Cookie":"sid=s", "X-Roles":"user"})
    assert res.json()["result"]["isError"] is True and "fictional" not in res.text


def test_walkthrough_bindings_are_executable(client):
    import re
    from pathlib import Path

    guide = Path(__file__).resolve().parents[2] / "docs" / "MCP.tr.md"
    commands = re.findall(r"`{3}json\n(.*?)`{3}", guide.read_text(), re.S)
    assert len(commands) == 3
    for raw in commands:
        assert client.post("/api/action", json=json.loads(raw)).status_code == 200
    targets = state(client)["catalog"]["targets"]
    assert [t["id"] for t in targets if t["active"].get("guardrail") == "ortak@1"] == [
        "staff-chat", "operations-tools"]


def test_new_tool_uses_route_checks_without_discovery_filter(client, monkeypatch):
    calls = []

    async def invoke(server, name, arguments):
        calls.append((name, arguments))
        return {"content": [{"type": "text", "text": "ok"}], "isError": False}

    monkeypatch.setattr(mcp_client, "invoke", invoke)
    blocked = call(client, "test@example.org", tool="new_tool")
    assert blocked.json()["result"]["isError"] is True
    assert not calls
    response = call(client, tool="new_tool", headers={"X-Request-ID": "d"*32})
    assert not response.json()["result"]["isError"]
    assert calls == [("new_tool", {"query":"Hello"})]
    event = state(client)["events"][0]
    assert event["policy_scope"] == "route" and event["request_id"] == "d"*32
    assert "tool" not in event
