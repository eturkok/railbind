"""Transactional audit journal. Only the relay can mark an entry delivered."""
from hashlib import sha256
import json
from time import time
from uuid import uuid4

from .correlation import request_id
from .telemetry import audit_fields


def now_ms():
    return int(time() * 1000)


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS rb_outbox (
        event_id TEXT PRIMARY KEY, kind TEXT NOT NULL, ref TEXT NOT NULL,
        created_ms BIGINT NOT NULL, request_id TEXT, payload TEXT NOT NULL, digest TEXT NOT NULL,
        due_ms BIGINT NOT NULL DEFAULT 0, lease TEXT, attempts INTEGER NOT NULL DEFAULT 0,
        ack_ms BIGINT, UNIQUE(kind, ref))""")
    db.execute("CREATE INDEX IF NOT EXISTS rb_request ON rb_outbox(request_id,created_ms DESC)")
    db.execute("""CREATE INDEX IF NOT EXISTS rb_due ON rb_outbox(due_ms, created_ms, event_id)
                  WHERE ack_ms IS NULL""")
    db.execute("""CREATE INDEX IF NOT EXISTS rb_wait ON rb_outbox(created_ms)
                  WHERE ack_ms IS NULL""")
    db.execute("""CREATE INDEX IF NOT EXISTS rb_done ON rb_outbox(created_ms)
                  WHERE ack_ms IS NOT NULL AND kind <> 'intent'""")
    db.execute("CREATE TABLE IF NOT EXISTS rb_inflight (trace TEXT PRIMARY KEY, ts BIGINT NOT NULL)")
    db.execute("CREATE INDEX IF NOT EXISTS rb_inflight_ts ON rb_inflight(ts)")


def append(store, db, kind, record):
    event_id = uuid4().hex
    fields = audit_fields(kind, record)
    fields.update(event_id=event_id, schema=1, service="railbind")
    # Tenant names can contain personal information. Use an opaque routing label.
    fields["scope"] = sha256(store.marker.encode()).hexdigest()
    ref = str(record.get("trace_id") or record.get("revision") or event_id)
    payload = json.dumps(fields, sort_keys=True, separators=(",", ":"), allow_nan=False)
    digest = sha256(payload.encode()).hexdigest()
    created = now_ms()
    # Schedule fresh work at the current time so overdue retries cannot starve.
    store.run(db, """INSERT INTO rb_outbox(event_id,kind,ref,created_ms,request_id,payload,digest,due_ms)
                     VALUES (?,?,?,?,?,?,?,?)""",
              (event_id, kind, ref, created, fields.get("request_id"), payload, digest, created))
    return fields


def draft_event(store, db, action, family, version):
    record = {"at": now_ms(), "kind": action, "ref": family, "version": version}
    if trace := request_id.get():
        record["request_id"] = trace
    if store.site:
        record["site"] = store.site.name
    return append(store, db, "draft", record)


def lookup(store, key):
    with store.connect() as db:
        rows = store.run(db, """SELECT payload,digest,ack_ms,attempts FROM rb_outbox
            WHERE request_id=? OR (kind IN ('decision','intent') AND ref=?)
            ORDER BY created_ms DESC, event_id LIMIT 51""", (key, key)).fetchall()
    matches = []
    for payload, digest, ack, attempts in rows[:50]:
        if sha256(payload.encode()).hexdigest() != digest:
            raise ValueError("Invalid journal digest")
        matches.append({"record": json.loads(payload), "ack_ms": ack, "attempts": attempts})
    return {"matches": matches, "more": len(rows) > 50}


def status(store):
    # Bound work during collector outages. Report a lower bound for deep queues.
    with store.connect(metrics=True) as db:
        pending, oldest, retried = db.execute("""
            SELECT count(*), min(created_ms), sum(CASE WHEN attempts > 1 THEN 1 ELSE 0 END)
            FROM (SELECT created_ms, attempts FROM rb_outbox WHERE ack_ms IS NULL
                  ORDER BY created_ms LIMIT 10001) q""").fetchone()
        unresolved = store.run(db, """SELECT trace FROM rb_inflight WHERE ts < ?
                                      ORDER BY ts LIMIT 101""", (now_ms() - 180000,)).fetchall()
    return {"pending": pending, "oldest_seconds": max(0, (now_ms() - oldest) // 1000) if oldest else 0,
            "retried": retried or 0, "unresolved": len(unresolved),
            "traces": [row[0] for row in unresolved[:10]], "hold": store.hold}


def expire(store, before):
    if store.hold:
        return 0
    with store.connect() as db:
        if store.production and store.postgres:
            return store.run(db, "SELECT public.rb_expire(?)", (before,)).fetchone()[0]
        if not store.production:
            store.run(db, "DELETE FROM rb_outbox WHERE created_ms < ?", (before,))
            store.run(db, "DELETE FROM rb_inflight WHERE ts < ?", (before,))
            return store.run(db, "DELETE FROM events WHERE ts < ?", (before,)).rowcount
        # SQLite production simulation for the contract tests.
        keys = db.execute("""SELECT kind,ref FROM rb_outbox o WHERE ack_ms IS NOT NULL
            AND created_ms < ? AND kind <> 'intent' AND NOT EXISTS (
              SELECT 1 FROM rb_outbox i WHERE i.ref=o.ref AND i.kind='intent' AND i.ack_ms IS NULL)
            ORDER BY created_ms LIMIT 1000""", (before,)).fetchall()
        for kind, ref in keys:
            if kind == "decision":
                db.execute("DELETE FROM events WHERE trace=?", (ref,))
                db.execute("DELETE FROM rb_outbox WHERE kind='intent' AND ref=?", (ref,))
            db.execute("DELETE FROM rb_outbox WHERE kind=? AND ref=?", (kind, ref))
        return len(keys)
