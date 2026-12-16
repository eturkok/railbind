"""Regression checks for gateway contracts added in 0.9."""
import json
import logging

from fastapi.testclient import TestClient
import pytest

from railbind import api, documents, mcp_client, models
from railbind.telemetry import audit

TOOL = {"type": "function", "function": {"name": "status", "parameters": {"type": "object"}}}
CALL = {"type": "function", "id": "call_1", "function": {"name": "status", "arguments": "{}"}}
PROMPT = {"role": "user", "content": "Hello"}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("RB_SITE_ID", "dc-a")
    with TestClient(api.create_app(tmp_path / "test.db")) as app:
        yield app


def post(client, **options):
    return client.post("/v1/chat/completions", json={"model": "staff-chat", "messages": [PROMPT], **options})


def change(client, kind, **kwargs):
    revision = client.get("/health").json()["revision"]
    return client.post("/api/action", json={"revision": revision, "kind": kind, **kwargs})


def events(client):
    return client.app.state.store.events()


def test_hot_path_reads_only_digest_and_updates_immediately(client):
    store = client.app.state.store
    assert post(client).is_success
    assert store.read_versioned(1)[0] is None
    assert change(client, "route_status", target="staff-chat", enabled=False).is_success
    assert post(client).json()["error"]["code"] == "UNKNOWN_TARGET"
    assert store.read_versioned(1)[0]["revision"] == 2
    assert change(client, "route_status", target="staff-chat", enabled=True).is_success
    assert post(client).is_success


def test_cold_pin_and_invalid_settings(monkeypatch, tmp_path):
    monkeypatch.setenv("RB_MIN_CATALOG_SHA256", "0" * 64)
    monkeypatch.setenv("RB_SITE_ID", "dc-a")
    with pytest.raises(ValueError):
        api.create_app(tmp_path / "catalog.db")
    monkeypatch.setenv("RB_MIN_CATALOG_REVISION", "1")
    with TestClient(api.create_app(tmp_path / "catalog.db", "runtime")) as rt:
        assert rt.get("/health").json()["error"]["code"] == "CATALOG_DIVERGED"
        assert post(rt).status_code == 503


def test_sse_is_reconstructed_only_after_audit(client, monkeypatch):
    normal = post(client).json()["choices"][0]["message"]["content"]
    r = post(client, stream=True)
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["x-trace-id"] == events(client)[0]["trace_id"]
    frames = [s.removeprefix("data: ") for s in r.text.strip().split("\n\n")]
    assert frames.pop() == "[DONE]"
    data = [json.loads(s)["choices"][0] for s in frames]
    assert data[-1]["finish_reason"] == "stop"
    assert "".join(d["delta"].get("content", "") for d in data) == normal
    for text in ("Output test", "test@example.org"):
        r = post(client, messages=[{**PROMPT, "content": text}], stream=True)
        assert r.status_code == 403 and "data:" not in r.text

    def fail(event):
        raise OSError

    monkeypatch.setattr(client.app.state.store, "record", fail)
    r = post(client, stream=True)
    assert r.status_code == 503 and "data:" not in r.text


def proposal(call=CALL):
    return {"role": "assistant", "content": None, "tool_calls": [call]}


def remote(client, monkeypatch, result):
    rt = client.app.state.runtime
    _, routes = rt.snapshot()
    routes["staff-chat"][1]["guarded"] = {"profile": "chat", "id": "assistant-demo"}
    requests = []

    async def reply(profile, payload):
        requests.append(payload)
        return {"choices": [{"message": result, "finish_reason": "tool_calls"}]}

    monkeypatch.setattr(models, "post", reply)
    return requests


def test_propose_functions_without_execution(client, monkeypatch):
    calls = remote(client, monkeypatch, proposal())
    reply = post(client, tools=[TOOL])
    assert reply.json()["choices"][0]["message"] == proposal()
    assert len(calls) == 1 and calls[0]["tools"] == [TOOL]
    assert "arguments" not in str(events(client))
    assert '"index": 0' in post(client, tools=[TOOL], stream=True).text
    messages = [PROMPT, proposal(), {"role": "tool", "tool_call_id": "call_1", "content": "test@example.org"}]
    assert post(client, messages=messages, tools=[TOOL]).status_code == 403
    assert len(calls) == 2


@pytest.mark.parametrize("arguments,status", [
    ('{"q":"test\\u0040example.org"}', 403), ('{"k":1,"k":2}', 503), ("[]", 503), ("", 503),
])
def test_proposals_are_fully_evaluated(client, monkeypatch, arguments, status):
    remote(client, monkeypatch, proposal({**CALL, "function": {"name": "status", "arguments": arguments}}))
    r = post(client, tools=[TOOL], stream=True)
    assert r.status_code == status and "data:" not in r.text and "arguments" not in r.text


def test_unknown_and_replayed_proposals(client, monkeypatch):
    remote(client, monkeypatch, proposal())
    assert post(client, tools=[{"type": "function", "function": {**TOOL["function"], "name": "other"}}]).status_code == 503
    result = {"role": "tool", "tool_call_id": "call_1", "content": "fine"}
    assert post(client, messages=[PROMPT, proposal(), result], tools=[TOOL]).status_code == 503
    for messages in ([result], [PROMPT, proposal()], [PROMPT, proposal(), result, result]):
        assert post(client, messages=messages, tools=[TOOL]).status_code == 422


def test_shadow_verdict_does_not_change_active_or_replay(client, monkeypatch):
    assert change(client, "guardrail", family="sample", name="Sample", policies=["privacy@1"]).is_success
    assert change(client, "shadow", target="staff-chat", guardrail="sample@1").is_success
    assert post(client, messages=[{**PROMPT, "content": "Output test"}]).status_code == 403
    event = events(client)[0]
    assert event["decision"] == "block" and event["shadow_decision"] == "allow"
    assert change(client, "shadow", target="operations-tools", guardrail="sample@1").is_success
    attempts = []

    async def invoke(*args):
        attempts.append(1)
        return {"content": [{"type": "text", "text": "done"}], "isError": False}

    monkeypatch.setattr(mcp_client, "invoke", invoke)
    r = client.post("/v1/mcp/operations-tools", headers={"MCP-Protocol-Version": mcp_client.LEGACY},
                    json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                          "params": {"name": "get_status", "arguments": {}}})
    assert r.is_success and attempts == [1]
    assert events(client)[0]["shadow_decision"] == "allow"
    assert change(client, "shadow", target="staff-chat", guardrail=None).is_success
    assert post(client).is_success and "shadow_decision" not in events(client)[0]


def test_runtime_document_binding_and_privacy(client, monkeypatch):
    body = {"model": "procedure-search", "document": "YWJj", "file_type": "txt", "text": "How long?"}
    url = "/v1/documents/chat"
    assert client.post(url, json=body).status_code == 422
    store = client.app.state.store
    state = store.read()
    state["models"][-1]["profile"] = "embedding"
    state["models"][-1]["threshold"] = .5
    state["targets"][1]["active"]["embedding"] = "embedding-demo"
    state["revision"] += 1
    state["changes"] = [{"kind": "fixture"}]
    store._commit(state, 1)

    async def prepare(trial):
        return "test@example.org" if trial.text == "sensitive" else "Five days"

    async def embed(profile, inputs):
        return [[1.0]] * len(inputs)

    monkeypatch.setattr(documents, "prepare", prepare)
    monkeypatch.setattr(models, "embed", embed)
    assert client.post(url, json=body).json()["answer"] == "Five days"
    assert client.post(url, json={**body, "text": "sensitive"}).status_code == 403
    assert client.post(url, json={**body, "embedding": "unexpected"}).status_code == 422
    assert "Five days" not in str(events(client)) and "test@example.org" not in str(events(client))


def test_discovery_drift_needs_another_preview(client, monkeypatch):
    tools = [{"name": "one", "inputSchema": {"type": "object"}}]

    async def discover(server):
        return list(tools)

    monkeypatch.setattr(mcp_client, "discover", discover)
    server = {"id": "demo-tools", "name": "Demo", "url": "https://example.org/mcp"}
    assert change(client, "mcp", server=server).is_success
    path = "/api/mcp/demo-tools/preview?revision=2"
    tools.append({**tools[0], "name": "two"})
    digest = client.post(path, json={}).json()["sha256"]
    tools.append({**tools[0], "name": "three"})
    assert change(client, "refresh_mcp", server_id=server["id"], expected_sha256=digest).status_code == 409
    digest = client.post(path, json={}).json()["sha256"]
    assert change(client, "refresh_mcp", server_id=server["id"], expected_sha256=digest).is_success


def test_audit_allow_list(caplog):
    caplog.set_level(logging.INFO, logger="railbind.events")
    audit("decision", {"trace_id": "abc", "prompt": "secret", "steps": [{"data": "private"}]})
    record = json.loads(caplog.records[-1].message)
    assert record["event"] == "decision" and record["trace_id"] == "abc"
    assert record["timestamp"].endswith("+00:00") and record["service"] == "railbind"
    assert "prompt" not in record and "steps" not in record


def test_metrics_labels_and_listener_isolation(tmp_path, monkeypatch):
    prometheus = pytest.importorskip("prometheus_client")
    monkeypatch.setenv("RB_METRICS_PORT", "9090")
    app = api.create_app(tmp_path / "scrape.db", "runtime")
    with TestClient(app) as client:
        assert client.get("/metrics").status_code == 404
        assert client.get("/health").status_code == 200
        assert post(client, messages=[{**PROMPT, "content": "test@example.org"}]).status_code == 403
        data = prometheus.generate_latest(app.state.store.telemetry.registry).decode()
        assert 'railbind_decisions_total{decision="block",origin="proxy"} 1.0' in data
        assert 'railbind_duration_seconds_count{route="chat"} 1.0' in data
        assert "example.org" not in data and "staff-chat" not in data
