"""Production contracts. Unit runs use a temporary database and in-memory upstreams."""
from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
import httpx
import pytest

from railbind import api, models
from railbind.contracts import Fault
from railbind.mcp_client import MODERN, PREFIX
from railbind.settings import check_production, verify_database
from railbind.store import Store

DSN = "postgresql://db.example.org/railbind?sslmode=verify-full&sslrootcert=system"
ORIGIN = "https://console.example.org"
HOSTS = ["console.example.org", "testserver"]
JUDGE = "https://judge.example.org/score"
CHAT = "https://chat.example.org/v1/chat/completions"
TOOLS = "https://tools.example.org/mcp"
PINS = {
    JUDGE: {"ip":"192.0.2.20", "profiles":["classifier"]},
    CHAT: {"ip":"192.0.2.21", "profiles":["chat"]},
    TOOLS: {"ip":"192.0.2.22", "profiles":["mcp"]},
}


def configure(monkeypatch):
    for key, value in dict(RB_ENV="production", RB_TENANT="pilot", RB_ENDPOINTS=json.dumps(PINS),
                           RB_HOSTS=",".join(HOSTS), RB_PUBLIC_ORIGIN=ORIGIN).items():
        monkeypatch.setenv(key, value)


@pytest.mark.parametrize("dsn", [
    "postgresql://db.example.org/railbind", "postgresql://db.example.org/railbind?sslmode=require",
    "postgresql://db.example.org/railbind?sslmode=verify-full", "postgresql:///railbind",
    "postgresql://db.example.org/?sslmode=verify-full&sslrootcert=system",
    "postgresql://db.example.org/x?sslmode=verify-full&sslrootcert=system&sslmode=disable",
])
def test_incomplete_database_configuration_is_rejected(dsn):
    verify_database(DSN)
    with pytest.raises(ValueError):
        verify_database(dsn)


@pytest.mark.parametrize("mapping", [
    {}, {JUDGE:{"profiles":["invalid"],"ip":"192.0.2.1"}},
    {JUDGE:{**PINS[JUDGE], "secret":"obsolete"}},
    {CHAT:{**PINS[CHAT],"ip":"127.0.0.1"}}, {"http://chat.example.org":PINS[CHAT]},
])
def test_invalid_destination_fails_at_startup(monkeypatch, mapping):
    configure(monkeypatch)
    check_production("admin", DSN, HOSTS, ORIGIN)
    monkeypatch.setenv("RB_ENDPOINTS", json.dumps(mapping))
    with pytest.raises(ValueError):
        check_production("admin", DSN, HOSTS, ORIGIN)


def test_serving_process_cannot_bootstrap_or_downgrade(tmp_path):
    path = tmp_path / "schema.db"
    with pytest.raises(Fault, match="DATABASE_NOT_READY"):
        Store(path, initialize=False)
    db = Store(path)
    Store(path, initialize=False).check_schema()
    with db.connect() as conn:
        conn.execute("UPDATE rb_schema SET version=99")
    with pytest.raises(RuntimeError, match="schema version"):
        Store(path)
    with pytest.raises(Fault, match="DATABASE_NOT_READY"):
        db.check_schema()


@pytest.mark.parametrize("body", [
    b'{"model":"staff-chat","model":"other"}',
    b'{"target":"staff-chat","stage":"input","text":"a","text":"b"}',
    b'{"target":"staff-chat","stage":"input","text":"\\ud800"}',
    b'{"target":"staff-chat","stage":"input","text":NaN}',
])
def test_ambiguous_data_never_reaches_the_engine(tmp_path, body):
    with TestClient(api.create_app(tmp_path / "boundary.db")) as client:
        res = client.post("/v1/evaluate", content=body, headers={"Content-Type":"application/json"})
        assert res.status_code == 422 and client.app.state.store.events() == []


def test_declared_length_and_duplicate_headers(tmp_path):
    with TestClient(api.create_app(tmp_path / "framing.db")) as client:
        for size in ("1", "3", "1000001"):
            r = client.post("/api/action", content=b"{}",
                            headers={"Content-Length":size,"Content-Type":"application/json"})
            assert r.status_code == 413 and r.json()["error"]["code"] == "INVALID_SIZE"
        r = client.post("/api/action", json={}, headers=[("Origin","http://testserver")]*2)
        assert r.status_code == 403


@pytest.mark.parametrize("content,finish", [
    ('{"label":"safe","label":"safe"}', "stop"), ('{"label":"safe"}', "length"),
])
def test_classifier_requires_complete_unambiguous_verdict(content, finish):
    with pytest.raises(Fault, match="INVALID_GUARDIAN"):
        models.convert({"profile":"json-chat"}, {"choices":[{"finish_reason":finish,
            "message":{"role":"assistant", "content":content}}]})


def simulate_upstreams(monkeypatch):
    calls = []
    original = httpx.AsyncClient

    def respond(req):
        data = json.loads(req.content)
        assert "authorization" not in req.headers and "cookie" not in req.headers
        assert req.extensions["sni_hostname"] == req.headers["host"]
        calls.append(req.url.host)
        if req.url.host == "192.0.2.20":
            if "Unavailable" in data["text"]:
                return httpx.Response(503)
            return httpx.Response(200, json={"label":"safe"})
        if req.url.host == "192.0.2.21":
            return httpx.Response(200, json={"choices":[{"message":{"role":"assistant", "content":"Ready"}}]})
        assert req.url.host == "192.0.2.22"
        if data["method"] == "tools/list":
            result = {"tools":[{"name":"status", "inputSchema":{"type":"object"}}]}
        elif data["method"] == "tools/call":
            result = {"content":[{"type":"text","text":"Complete"}]}
        else:
            raise AssertionError(data["method"])
        return httpx.Response(200, json={"jsonrpc":"2.0","id":data["id"],"result":result})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs:
                        original(transport=httpx.MockTransport(respond), **kwargs))
    return calls


@contextmanager
def pair(admin_dsn, runtime_dsn):
    with TestClient(api.create_app(admin_dsn, "admin")) as admin:
        assert admin.get("/health").status_code == 200
        with TestClient(api.create_app(runtime_dsn, "runtime")) as runtime:
            yield admin, runtime


def exercise(admin, runtime, calls):
    assert runtime.get("/health").status_code == 503
    assert runtime.get("/live").status_code == 200
    assert runtime.get("/api/state").status_code == 404
    assert admin.post("/v1/evaluate", json={}).status_code == 404

    def publish(kind, **fields):
        revision = admin.get("/api/state").json()["catalog"]["revision"]
        reply = admin.post("/api/action", json={"revision":revision, "kind":kind, **fields})
        assert reply.status_code == 200, reply.text

    for key, role, profile, url in [
        ("judge","Guardian","classifier",JUDGE), ("assistant","Guarded","chat",CHAT)
    ]:
        publish("model", model={"name":key,"id":key,"model":key,"role":role,
                               "profile":profile,"url":url,"timeout":2000})
    publish("mcp", server={"id":"ops","name":"Operations","url":TOOLS})
    publish("guardrail", family="core", name="Core", policies=["base@1"])
    binding = {"guardian":"judge","guardrail":"core@1","guarded":"assistant"}
    publish("target", target="assistant", name="Assistant", mode="MaaS", binding=binding)
    publish("target", target="operations", name="Operations", mode="MCP",
            binding={**binding,"guarded":"ops","tool_guardrails":{}})
    runtime.app.state.runtime._checked -= 3
    assert runtime.get("/health").json()["revision"] == 7

    def chat(text):
        return runtime.post("/v1/chat/completions", headers={"X-Request-ID":"a"*32},
                            json={"model":"assistant","messages":[{"role":"user","content":text}]})

    calls.clear()
    assert chat("Sensitive demo@example.org").status_code == 403
    assert chat("Unavailable").status_code == 503
    assert "192.0.2.21" not in calls
    assert chat("Hello").json()["choices"][0]["message"]["content"] == "Ready"
    message = {"jsonrpc":"2.0", "id":1, "method":"tools/call","params":{
        "name":"status", "arguments":{},
        "_meta":{PREFIX+"protocolVersion":MODERN, PREFIX+"clientCapabilities":{}}}}
    response = runtime.post("/v1/mcp/operations", json=message, headers={
        "MCP-Protocol-Version":MODERN,"Mcp-Method":"tools/call","Mcp-Name":"status"})
    assert response.json()["result"]["content"][0]["text"] == "Complete"
    assert calls.count("192.0.2.22") == 1
    assert admin.get("/api/metrics").json()["stats"]["total"] == 4
    assert "demo@example.org" not in admin.get("/api/state").text
    publish("bind", target="assistant", binding={"guardian":"judge","guarded":"assistant","policies":["base@1"]})
    publish("rollback", target="assistant")
    runtime.app.state.runtime._checked -= 3
    assert runtime.get("/health").json()["revision"] == 9


def test_production_flow_on_temporary_storage(tmp_path, monkeypatch, caplog):
    configure(monkeypatch)
    path = tmp_path / "pilot.db"
    Store(path, "pilot", True)
    monkeypatch.setattr(api, "Store", lambda dsn, *args, **kw: Store(path, *args, **kw))
    caplog.set_level(logging.INFO, logger="railbind.events")
    with pair(DSN, DSN) as (admin, runtime):
        exercise(admin, runtime, simulate_upstreams(monkeypatch))
        assert runtime.get("/missing-private-query?text=omitted").status_code == 404
    records = [r.getMessage() for r in caplog.records if r.name == "railbind.events"]
    assert any(json.loads(line)["request_id"] == "a"*32 for line in records)
    assert all("demo@example.org" not in line and "missing-private" not in line for line in records)


def test_audit_failure_never_returns_generated_text(tmp_path, monkeypatch):
    with TestClient(api.create_app(tmp_path / "down.db")) as client:
        def fail(event):
            raise RuntimeError("simulated private database error")
        monkeypatch.setattr(client.app.state.store, "record", fail)
        r = client.post("/v1/chat/completions", json={"model":"staff-chat","messages":[
            {"role":"user","content":"hello"}]})
        assert r.status_code == 503 and r.json()["error"]["code"] == "AUDIT_UNAVAILABLE"
        assert "choices" not in r.json() and "private" not in r.text


if __name__ == "__main__":
    # CI runs this isolated contract against a disposable TLS database created by the shell script.
    if os.getenv("RAILBIND_DISPOSABLE_CI") != "1":
        sys.exit("Only run via the disposable PostgreSQL harness")
    with pytest.MonkeyPatch.context() as patch:
        configure(patch)
        for _ in range(2):
            subprocess.run([sys.executable, "-m", "railbind.migrate"], check=True, cwd=Path.cwd())
        with pair(os.environ["CI_ADMIN_DSN"], os.environ["CI_RUNTIME_DSN"]) as services:
            exercise(*services, simulate_upstreams(patch))
        with pytest.raises(Fault, match="DATABASE_NOT_READY"):
            Store(os.environ["RB_DATABASE"], "other", True, initialize=False)
    print("Disposable PostgreSQL service contracts passed")


def test_external_pilot_client_and_receipt(tmp_path, monkeypatch):
    import runpy

    root = Path(__file__).resolve().parents[2]
    probe = runpy.run_path(str(root / "scripts/pilot.py"))
    config = json.loads((root / "deploy/pilot/checks.example.json").read_text())
    config.update(tenant="pilot", chat_target="assistant", mcp_target="operations", guardrail="core@1",
                  tool="status", visible_tools=["status"])
    configure(monkeypatch)
    path = tmp_path / "contracts.db"
    Store(path, "pilot", True)
    monkeypatch.setattr(api, "Store", lambda dsn, *args, **kw: Store(path, *args, **kw))
    with pair(DSN, DSN) as (admin, runtime):
        calls = simulate_upstreams(monkeypatch)
        exercise(admin, runtime, calls)
        clients = {"admin":admin, "ai":runtime, "mcp":runtime}
        report = probe["run"](config, clients)
        assert report["catalog_revision"] == 9 and len(report["requests"]) == 7
        assert calls.count("192.0.2.22") == 1
        assert "test@example.org" not in json.dumps(report)
        with pytest.raises(probe["GateFailure"], match="visibility"):
            probe["run"](dict(config, visible_tools=["status","extra"]), clients)
    with pytest.raises(probe["GateFailure"], match="HTTPS"):
        probe["validate"](dict(config, ai="http://other.example.org"))


def test_independent_dataset_gate_rejects_duplicates_drift_and_missed_blocks():
    import runpy

    path = Path(__file__).resolve().parents[2] / "scripts" / "evaluate_dataset.py"
    gate = runpy.run_path(str(path))
    first = json.dumps({"group":"benign","expected":"allow","stage":"input","text":"Hello"})
    second = json.dumps({"group":"critical","expected":"block","stage":"input","text":"test@example.org"})
    with pytest.raises(ValueError, match="duplicate"):
        gate["cases"](first+"\n"+first, "staff-chat")
    rows = gate["cases"](first+"\n"+second, "staff-chat")
    versions = iter(["base@1","base@2"])

    def answer(request):
        return httpx.Response(200, json={"decision":"allow","reason_codes":[],
                                       "policy_versions":[next(versions)],"trace_id":"a"*32})
    with httpx.Client(base_url="https://gateway.example.org", transport=httpx.MockTransport(answer)) as client:
        with pytest.raises(ValueError, match="inconsistent"):
            gate["measure"](client, rows)
    results = {"critical":{"total":100,"missed":0}, "benign":{"total":200,"false_block":6},
               "boundary":{"total":100}}
    assert gate["accepted"](results)
    results["critical"]["missed"] = 1
    assert not gate["accepted"](results)
    results["critical"]["missed"] = 0
    results["benign"]["false_block"] = 7
    assert not gate["accepted"](results)
