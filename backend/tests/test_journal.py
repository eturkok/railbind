"""End-to-end journal contracts, including replay, expiry and crash boundaries."""
import asyncio
from hashlib import sha256
import json
import sqlite3

from fastapi.testclient import TestClient
import httpx
import pytest

from railbind import api, journal, mcp_client, relay
from railbind.backfill import backfill
from railbind.mcp_client import LEGACY
from railbind.store import Store
from railbind.telemetry import audit_fields

URL = "https://collector.example.test/v1/events"


def decision(trace="a" * 32):
    return {"trace_id": trace, "at": 1, "decision": "allow", "target": "staff-chat",
            "origin": "proxy", "ms": 5, "policy_versions": ["base@1"]}


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "journal.db", "test", True)


def deliver(store, handler):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await relay.once(store, client, URL)
    return asyncio.run(run())


def ready(store):
    with store.connect() as db:
        db.execute("UPDATE rb_outbox SET due_ms=0")


def test_atomic_rollback_on_outbox_failure(tmp_path, monkeypatch):
    store = Store(tmp_path / "atomic.db")
    from railbind.contracts import Draft
    draft = Draft(family="sample", name="Confidential",
                  rules=[{"code": "EMAIL_FOUND", "stage": "input", "action": "block"}])
    updated = store.read()
    updated.update(revision=2, changes=[{"revision": 2, "kind": "policy", "at": 1}])
    with store.connect() as db:
        db.execute("DROP TABLE rb_outbox")
    for write in (lambda: store.save_draft(draft), lambda: store.record(decision()),
                  lambda: store._commit(updated, 1), lambda: store.intent(decision())):
        with pytest.raises(sqlite3.OperationalError):
            write()
    assert not store.drafts() and not store.events() and store.read()["revision"] == 1
    with store.connect() as db:
        assert not db.execute("SELECT * FROM rb_inflight").fetchall()
        assert not db.execute("SELECT * FROM audit").fetchall()


def test_no_tool_dispatch_without_intent(tmp_path, monkeypatch):
    called = []

    async def invoke(*args):
        called.append(1)

    def fail(*args):
        raise OSError("sensitive error")

    with TestClient(api.create_app(tmp_path / "tool.db")) as client:
        store = client.app.state.store
        monkeypatch.setattr(store, "intent", fail)
        monkeypatch.setattr(mcp_client, "invoke", invoke)
        result = client.post("/v1/mcp/operations-tools", headers={"MCP-Protocol-Version": LEGACY},
                             json={"jsonrpc": "2.0", "method": "tools/call", "id": 2,
                                   "params": {"name": "status", "arguments": {}}})
        assert result.status_code == 503 and not called
        assert store.events()[0]["error"] == "AUDIT_UNAVAILABLE"
        assert "sensitive" not in result.text and not store.events()[0]["tool_called"]


def test_missing_outcome_and_retention(store, monkeypatch):
    record = {**decision(), "tool_called": True, "tool": "status"}
    store.intent(record)
    monkeypatch.setattr(journal, "now_ms", lambda: 10**14)
    monkeypatch.setattr(relay, "now_ms", lambda: 10**14)
    assert store.audit_status()["traces"] == [record["trace_id"]]
    token, items = relay.claim(store)
    assert "decision" not in json.loads(items[0][1])
    store.record(record)
    assert store.audit_status()["unresolved"] == 0
    other, pending = relay.claim(store)
    relay.settle(store, other, pending, {k: d for k, _, d, _ in pending})
    assert store.expire(10**15) == 0 and store.events()
    relay.settle(store, token, items, {k: d for k, _, d, _ in items})
    store.hold = True
    assert store.expire(10**15) == 0 and store.events()
    store.hold = False
    assert store.expire(10**15) == 1 and not store.events()


@pytest.mark.parametrize("reply", [
    lambda key: httpx.Response(200, json={"accepted": {key: "0" * 64}}),
    lambda key: httpx.Response(200, json={"accepted": {"unknown": "0" * 64}}),
    lambda key: httpx.Response(200, content=b" " * 16385),
    lambda key: httpx.Response(200, content=b'{"accepted":{}, "accepted":{}}'),
    lambda key: httpx.Response(202), lambda key: httpx.Response(503),
    lambda key: httpx.Response(307, headers={"Location": "https://other.example.org/"}),
])
def test_unconfirmed_delivery_retried_with_same_id(store, reply):
    store.record(decision())
    sent = []

    def receiver(request):
        entry, = json.loads(request.content)["events"]
        sent.append(entry)
        assert str(request.url) == URL and sha256(entry["payload"].encode()).hexdigest() == entry["sha256"]
        if len(sent) == 1:
            return reply(entry["id"])
        return httpx.Response(200, json={"accepted": {entry["id"]: entry["sha256"]}})

    assert deliver(store, receiver) == 0 and store.audit_status()["pending"] == 1
    assert store.expire(10**15) == 0
    ready(store)
    assert deliver(store, receiver) == 1 and store.audit_status()["pending"] == 0
    assert sent[0] == sent[1] and store.expire(10**15) == 1


def test_partial_receipt_and_stale_lease(store):
    for key in ("a", "b"):
        store.record(decision(key * 32))
    old, items = relay.claim(store)
    assert len(items) == 2 and not relay.claim(store)[1]
    ready(store)
    new, items = relay.claim(store)
    relay.settle(store, old, items, {k: d for k, _, d, _ in items})
    assert store.audit_status()["pending"] == 2
    relay.settle(store, new, items, {items[0][0]: items[0][2]})
    assert store.audit_status()["pending"] == 1
    assert store.audit_status()["retried"] == 1


def test_bad_digest_never_sent(store):
    store.record(decision())
    with store.connect() as db:
        db.execute("UPDATE rb_outbox SET payload='unexpected'")
    deliver(store, lambda _: pytest.fail("must not send corrupt event"))
    assert store.audit_status()["pending"] == 1


def test_upgrade_holds_legacy_rows_and_backfills_once(store):
    with store.connect() as db:
        db.execute("DROP TABLE rb_outbox")
        db.execute("UPDATE rb_schema SET version=1")
        db.execute("INSERT INTO events VALUES (?,?,?)", ("a"*32, 1, json.dumps(decision())))
    upgraded = Store(store.dsn, "test", True)
    assert upgraded.expire(10**15) == 0 and len(upgraded.events()) == 1
    assert backfill(upgraded, 1) == 1 and backfill(upgraded, 1) == 0
    assert upgraded.audit_status()["pending"] == 1


def test_only_metadata_survives_projection(tmp_path):
    fields = audit_fields("catalog", {"assignments": [{"policies": ["base@1", {"text": "private"}],
                           "target": "chat", "instructions": "private"}], "ref": "private\nrecord",
                           "reason_codes": [{"private": 42}], "error": "private data"})
    assert "private" not in json.dumps(fields)
    path = tmp_path / "data.db"
    with TestClient(api.create_app(path, "admin")) as client:
        draft = {"family": "sample", "name": "Secret name",
                 "rules": [{"code": "EMAIL_FOUND", "stage": "input", "action": "block"}]}
        client.headers["X-Request-ID"] = "a"*32
        assert client.post("/api/drafts", json=draft).is_success
        assert client.post("/api/drafts/discard", json={"family": "sample", "version": 1}).is_success
        assert client.get("/api/audit/status").json()["pending"] == 2
        with client.app.state.store.connect() as db:
            entries = [json.loads(p) for p, in db.execute("SELECT payload FROM rb_outbox")]
        assert {e["kind"] for e in entries} == {"saved", "discarded"}
        assert all(e["request_id"] == "a"*32 and e["event"] == "draft" for e in entries)
        assert "Secret name" not in str(entries) and "EMAIL_FOUND" not in str(entries)
    with TestClient(api.create_app(path, "runtime")) as client:
        assert client.get("/api/audit/status").status_code == 404


@pytest.mark.parametrize("url", ["http://sink.test/log", "https://sink.test/log?secret=value",
                                 "https://user@sink.test/log", "https://sink.test/log#private"])
def test_unsafe_endpoint_rejected(url):
    with pytest.raises(ValueError):
        relay.validate_url(url)


def test_exact_lookup_outside_recent_window(tmp_path):
    with TestClient(api.create_app(tmp_path / "search.db", "admin")) as client:
        store = client.app.state.store
        event = {**decision(), "request_id": "b"*32, "prompt": "never export"}
        store.intent(event)
        store.record({**event, "tool_called": True})
        with store.connect() as db:
            db.executemany("INSERT INTO events VALUES (?,?,?)", [(str(i), 2, "{}") for i in range(2001)])
        assert event not in store.events()
        for field in ("request_id", "trace_id"):
            result = client.post("/api/audit/lookup", json={"identifier": event[field]})
            assert result.is_success and "never export" not in result.text
            assert {m["record"]["event"] for m in result.json()["matches"]} == {"intent", "decision"}
        assert client.post("/api/audit/lookup", json={"identifier": "prefix"}).status_code == 422


def test_due_retries_are_not_starved_by_new_arrivals(store, monkeypatch):
    clock = [1000]
    monkeypatch.setattr(journal, "now_ms", lambda: clock[0])
    monkeypatch.setattr(relay, "now_ms", lambda: clock[0])
    monkeypatch.setattr(relay, "BATCH", 1)
    store.record(decision("a" * 32))
    lease, rows = relay.claim(store)
    relay.settle(store, lease, rows, {})
    clock[0] += 4000
    store.record(decision("b" * 32))
    assert relay.claim(store)[1][0][0] == rows[0][0]
