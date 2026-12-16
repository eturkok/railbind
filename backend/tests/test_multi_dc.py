"""Two independent HTTP stacks sharing a disposable catalog. No real endpoints."""
from contextlib import contextmanager
import json
import sqlite3

from fastapi.testclient import TestClient
import pytest

from railbind import api, models
from railbind.mcp_client import LEGACY
from railbind.settings import verify_database
from railbind.site import configured_site


@contextmanager
def site(path, name, patch):
    patch.setenv("RB_SITE_ID", name)
    with TestClient(api.create_app(path, "admin")) as admin, TestClient(api.create_app(path, "runtime")) as rt:
        yield admin, rt


def chat(client, message="Hello"):
    return client.post("/v1/chat/completions", json={"model": "staff-chat",
                       "messages": [{"role": "user", "content": message}]})


def tools(client):
    return client.post("/v1/mcp/operations-tools", headers={"MCP-Protocol-Version": LEGACY},
                       json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})


def test_two_sites_and_one_writer(tmp_path, monkeypatch):
    path = tmp_path / "catalog.db"
    with site(path, "dc-a", monkeypatch) as (a, first), site(path, "dc-b", monkeypatch) as (b, second):
        assert first.get("/health").json()["site"] == "dc-a"
        assert second.get("/health").json()["site"] == "dc-b"
        change = {"kind": "guardrail", "revision": 1, "family": "support", "name": "Support",
                  "policies": ["base@1"]}
        assert a.post("/api/action", json=change).status_code == 200
        assert b.post("/api/action", json=change).status_code == 409
        bind = {"kind": "bind", "revision": 2, "target": "staff-chat",
                "binding": {"guardian": "guardian-demo", "guarded": "assistant-demo", "guardrail": "support@1"}}
        assert b.post("/api/action", json=bind).status_code == 200
        # No sleep or manual cache invalidation.
        left, right = [c.get("/health").json() for c in (first, second)]
        assert left["revision"] == right["revision"] == 3
        assert len(left["catalog_sha256"]) == 64 and left["catalog_sha256"] == right["catalog_sha256"]
        for client, name in ((first, "dc-a"), (second, "dc-b")):
            assert chat(client).status_code == 200
            assert tools(client).json()["result"]["tools"]
            r = client.post("/v1/evaluate", headers={"X-RailBind-Site": "spoofed"},
                            json={"target": "staff-chat", "stage": "input", "text": "test@example.org"})
            assert r.json()["decision"] == "block" and r.headers["X-RailBind-Site"] == name
        state = a.get("/api/state").json()
        assert state["session"]["site"] == "dc-a"
        assert state["catalog"]["changes"][0]["site"] == "dc-b"
        assert {e["site"] for e in state["events"]} == {"dc-a", "dc-b"}
        assert all(e["guardrail"] == "support@1" and e["revision"] == 3 for e in state["events"])
        assert b.get("/api/metrics").json()["stats"]["total"] == 4


def test_site_partition_fails_before_any_upstream_and_recovers(tmp_path, monkeypatch):
    path = tmp_path / "catalog.db"
    with site(path, "dc-a", monkeypatch) as (_, a), site(path, "dc-b", monkeypatch) as (_, b):
        assert a.get("/health").is_success and chat(a).is_success
        calls = []
        original = models.generate

        async def capture(*args, **kw):
            calls.append(1)
            return await original(*args, **kw)

        monkeypatch.setattr(models, "generate", capture)
        db = a.app.state.store
        db.dsn = str(tmp_path / "absent" / "down.db")
        assert a.get("/live").is_success and a.get("/health").status_code == 503
        assert chat(a).status_code == tools(a).status_code == 503
        assert not calls
        assert chat(b).is_success and tools(b).is_success and len(calls) == 1
        db.dsn = str(path)
        assert a.get("/health").is_success and chat(a).is_success


def test_failover_rejects_regression_fork_and_foreign_installation(tmp_path, monkeypatch):
    path = tmp_path / "catalog.db"
    with site(path, "dc-a", monkeypatch) as (admin, runtime):
        with sqlite3.connect(path) as db:
            old = db.execute("SELECT body FROM catalog").fetchone()[0]
        change = {"kind": "guardrail", "revision": 1, "family": "support", "name": "Support",
                  "policies": ["base@1"]}
        assert admin.post("/api/action", json=change).is_success
        assert runtime.get("/health").json()["revision"] == 2
        with sqlite3.connect(path) as db:
            current = db.execute("SELECT body FROM catalog").fetchone()[0]
            db.execute("UPDATE catalog SET rev=1, body=?", (old,))
        assert chat(runtime).json()["error"]["code"] == "CATALOG_BEHIND"
        assert admin.post("/api/action", json=change).status_code == 503
        with sqlite3.connect(path) as db:
            fork = json.loads(current)
            fork["targets"] = []
            db.execute("UPDATE catalog SET rev=2, body=?", (json.dumps(fork),))
        assert tools(runtime).json()["error"]["code"] == "CATALOG_DIVERGED"
        with sqlite3.connect(path) as db:
            db.execute("UPDATE catalog SET body=?", (current,))
            db.execute("UPDATE installation SET owner='development:other'")
        assert chat(runtime).json()["error"]["code"] == "DATABASE_NOT_READY"
        with sqlite3.connect(path) as db:
            db.execute("UPDATE installation SET owner='development:local'")
        assert chat(runtime).is_success


def test_minimum_revision_survives_a_cold_start(tmp_path, monkeypatch):
    path = tmp_path / "cold.db"
    monkeypatch.setenv("RB_MIN_CATALOG_REVISION", "2")
    with site(path, "dc-b", monkeypatch) as (_, rt):
        assert rt.get("/health").status_code == 503
        assert chat(rt).json()["error"]["code"] == "CATALOG_BEHIND"
        assert rt.get("/live").is_success


@pytest.mark.parametrize("value", ["", "dc A", "dc-a\n", "-dc", "dc-", "a" * 64])
def test_invalid_site_id(monkeypatch, value):
    monkeypatch.setenv("RB_SITE_ID", value)
    with pytest.raises(ValueError):
        configured_site()


def test_floor_requires_an_explicit_site(monkeypatch):
    monkeypatch.setenv("RB_MIN_CATALOG_REVISION", "1")
    with pytest.raises(ValueError):
        configured_site()


def test_database_candidates_and_session_requirements():
    dsn = "postgresql://db-a.example.org:5432,db-b.example.org:5432/rb?sslmode=verify-full&sslrootcert=system"
    verify_database(dsn)
    verify_database(dsn + "&target_session_attrs=read-write")
    for target in ("read-only", "standby", "prefer-standby"):
        with pytest.raises(ValueError):
            verify_database(dsn + "&target_session_attrs=" + target)
    with pytest.raises(ValueError):
        verify_database(dsn.replace("db-a.example.org:5432,", ","))


def test_readiness_probe_rejects_misdirection_and_drift(tmp_path, monkeypatch):
    from pathlib import Path
    import runpy

    compare = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/check_sites.py"))["compare"]
    path = tmp_path / "probe.db"
    with site(path, "dc-a", monkeypatch) as (_, a), site(path, "dc-b", monkeypatch) as (_, b):
        left, right = a.get("/health").json(), b.get("/health").json()
        states = {"dc-a": left, "dc-b": right}
        assert compare(states, 1)["revision"] == 1
        for key, wrong in (("site", "dc-a"), ("revision", 2), ("mode", "admin"),
                           ("version", "1.2.3"), ("catalog_sha256", "b" * 64), ("status", "down")):
            with pytest.raises(ValueError):
                compare({**states, "dc-b": {**right, key: wrong}}, 1)
        with pytest.raises(ValueError):
            compare(states, 2)


def test_site_does_not_replay_an_uncertain_tool_result(tmp_path, monkeypatch):
    from railbind import mcp_client

    attempts = []

    async def invoke(*args):
        attempts.append(1)
        return {"content": [{"type": "text", "text": "Complete"}], "isError": False}

    def failed_write(event):
        raise OSError("lost writer after dispatch")

    with site(tmp_path / "record.db", "dc-a", monkeypatch) as (_, rt):
        monkeypatch.setattr(mcp_client, "invoke", invoke)
        monkeypatch.setattr(rt.app.state.store, "record", failed_write)
        tool = tools(rt).json()["result"]["tools"][0]["name"]
        response = rt.post("/v1/mcp/operations-tools", headers={"MCP-Protocol-Version": LEGACY}, json={
            "jsonrpc": "2.0", "method": "tools/call", "id": 18, "params": {"name": tool, "arguments": {}}})
        assert response.status_code == 503
        assert len(attempts) == 1 and "Complete" not in response.text
