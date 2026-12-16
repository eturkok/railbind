"""Explicit, restartable schema-1 decision import. Use the owner offline."""
import os

from .journal import append
from .settings import installation, verify_database
from .store import Store
from .wire_json import decode


def backfill(store, size=500):
    previous, total = "", 0
    while True:
        with store.connect() as db:
            rows = store.run(db, """SELECT trace,body FROM events e WHERE trace > ?
                AND NOT EXISTS (SELECT 1 FROM rb_outbox WHERE kind='decision' AND ref=e.trace)
                ORDER BY trace LIMIT ?""", (previous, size)).fetchall()
            if not rows:
                return total
            for previous, raw in rows:
                record = decode(raw)
                if record.get("trace_id") != previous or type(record.get("at")) is not int:
                    raise ValueError("Invalid legacy record")
                append(store, db, "decision", record)
                total += 1


if __name__ == "__main__":
    tenant, production = installation("admin")
    if not production:
        raise SystemExit("Production migration credentials required")
    dsn = os.environ["RB_DATABASE"]
    verify_database(dsn)
    store = Store(dsn, tenant, True, initialize=False)
    try:
        print(f"Imported {backfill(store)} historical decisions")
    finally:
        store.close()
