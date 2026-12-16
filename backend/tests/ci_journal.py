"""Exercise least-privilege delivery and cleanup in the disposable TLS cluster."""
from concurrent.futures import ThreadPoolExecutor
import json
import os

import psycopg
from psycopg.errors import InsufficientPrivilege
import pytest

from railbind import relay
from railbind.store import Store


def test_postgres_delivery_and_grants():
    if os.getenv("RAILBIND_DISPOSABLE_CI") != "1":
        pytest.fail("Use the isolated PostgreSQL harness")
    owner = os.environ["CI_OWNER_DSN"]
    admin = Store(os.environ["CI_ADMIN_DSN"], "pilot", True, initialize=False)
    runtime = Store(os.environ["CI_RUNTIME_DSN"], "pilot", True, initialize=False)
    workers = [Store(os.environ["CI_RELAY_DSN"], "pilot", True, initialize=False) for _ in range(2)]
    try:
        for store, sql in [
            (admin, "DELETE FROM events WHERE false"),
            (admin, "UPDATE rb_outbox SET ack_ms=1 WHERE false"),
            (runtime, "SELECT * FROM rb_outbox"),
            (runtime, "SELECT public.rb_expire(1)"),
            (workers[0], "SELECT * FROM catalog"),
            (workers[1], "SELECT * FROM events"),
            (workers[0], "UPDATE rb_outbox SET payload='' WHERE false"),
            (workers[1], "DELETE FROM rb_outbox WHERE false"),
        ]:
            with pytest.raises(InsufficientPrivilege), store.connect() as db:
                db.execute(sql)
        baseline = admin.audit_status()
        assert baseline["pending"] == 13 and baseline["unresolved"] == 0
        with psycopg.connect(owner) as db:
            assert db.execute("SELECT count(*) FROM rb_inflight").fetchone() == (0,)
            assert db.execute("SELECT count(*) FROM rb_outbox WHERE kind='intent'").fetchone() == (1,)
        for i in range(60):
            runtime.record({"origin": "proxy", "decision": "block", "at": 5, "trace_id": f"{i:032x}"})
        with psycopg.connect(owner) as db:
            db.execute("UPDATE rb_outbox SET created_ms=1 WHERE payload::jsonb->>'at'='5'")
        assert admin.expire(10**14) == 0
        with ThreadPoolExecutor(2) as pool:
            batches = list(pool.map(relay.claim, workers))
        assert sorted(len(rows) for _, rows in batches) == [23, 50]
        assert len({k for _, rows in batches for k, *_ in rows}) == 73
        for worker, (lease, rows) in zip(workers, batches):
            assert all(json.loads(raw)["event_id"] == k for k, raw, _, _ in rows)
            relay.settle(worker, lease, rows, {k: digest for k, _, digest, _ in rows})
        assert admin.audit_status()["pending"] == 0
        assert admin.expire(10**14) == 60 and len(admin.events()) == 4
        assert admin.expire(10**14) == 0
    finally:
        for store in [admin, runtime, *workers]:
            store.close()


def test_development_postgres_expiry():
    if os.getenv("RAILBIND_DISPOSABLE_CI") != "1":
        pytest.fail("Use the isolated PostgreSQL harness")
    store = Store(os.environ["CI_DEV_DSN"])
    try:
        store.record({"at": 1, "trace_id": "f"*32, "decision": "allow"})
        assert store.audit_status()["pending"] == 1
        assert store.expire(10**14) == 1
        assert store.audit_status()["pending"] == 0 and not store.events()
    finally:
        store.close()
