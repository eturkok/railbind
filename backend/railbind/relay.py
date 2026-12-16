"""Transfer committed metadata to a durable collector. No model or tool access."""
import asyncio
from hashlib import sha256
import os
import re
import ssl
from urllib.parse import urlsplit
from uuid import uuid4

import httpx

from .journal import now_ms
from .settings import installation, verify_database
from .store import SCHEMA, Store
from .telemetry import configure_logging, emit
from .wire_json import decode

BATCH = 50
LEASE_MS = 60000


def validate_url(url):
    parts = urlsplit(url)
    if (not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?/[a-zA-Z0-9._/-]*", url)
            or parts.port == 0 or not parts.hostname):
        raise ValueError("Expected an HTTPS collector path without credentials, query or fragment")
    return url


def tls_context():
    ctx = ssl.create_default_context(cafile=os.environ["RB_RELAY_CA"])
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(os.environ["RB_RELAY_CERT"], os.environ["RB_RELAY_KEY"])
    return ctx


def check_writer(store, db):
    row = db.execute("""SELECT owner,version FROM installation,rb_schema
                        WHERE installation.id=1 AND rb_schema.id=1""").fetchone()
    if row != (store.marker, SCHEMA):
        raise ValueError("Invalid journal scope")


def claim(store):
    # A short database lease only. No transaction spans the network request.
    token = uuid4().hex
    lock = " FOR UPDATE SKIP LOCKED" if store.postgres else ""
    with store.connect() as db:
        check_writer(store, db)
        now = now_ms()
        rows = store.run(db, f"""UPDATE rb_outbox SET lease=?,due_ms=?,attempts=attempts+1
            WHERE event_id IN (SELECT event_id FROM rb_outbox
              WHERE ack_ms IS NULL AND due_ms <= ? ORDER BY due_ms,created_ms,event_id
              LIMIT ?{lock}) RETURNING event_id,payload,digest,attempts""",
                         (token, now + LEASE_MS, now, BATCH)).fetchall()
    return token, rows


def settle(store, token, rows, receipts):
    with store.connect() as db:
        check_writer(store, db)
        now = now_ms()
        for key, _, digest, attempts in rows:
            accepted = receipts.get(key) == digest
            delay = min(300, 2 ** min(attempts, 9)) * 1000
            store.run(db, """UPDATE rb_outbox SET ack_ms=?,lease=NULL,due_ms=?
                WHERE event_id=? AND lease=? AND digest=? AND ack_ms IS NULL""",
                      (now if accepted else None, now + delay, key, token, digest))


async def transfer(client, url, rows):
    # Preserve the original bytes for interoperable SHA-256 verification.
    expected = {}
    items = []
    for key, payload, digest, _ in rows:
        if sha256(payload.encode()).hexdigest() == digest and decode(payload)["event_id"] == key:
            expected[key] = digest
            items.append({"id": key, "sha256": digest, "payload": payload})
    if not items:
        return {}
    async with asyncio.timeout(12), client.stream("POST", url, json={"events": items},
            headers={"Accept-Encoding": "identity"}, follow_redirects=False) as response:
        if response.status_code not in (200, 201) or response.headers.get("content-encoding", "identity") != "identity":
            return {}
        body = bytearray()
        async for part in response.aiter_bytes():
            if len(body) + len(part) > 16384:
                return {}
            body.extend(part)
    message = decode(body)
    receipts = message.get("accepted") if isinstance(message, dict) else None
    if not isinstance(receipts, dict) or not receipts.keys() <= expected.keys():
        return {}
    return {key: value for key, value in receipts.items() if value == expected[key]}


async def once(store, client, url):
    token, rows = await asyncio.to_thread(claim, store)
    if not rows:
        return 0
    try:
        receipts = await transfer(client, url, rows)
    except (TimeoutError, httpx.HTTPError, ValueError, RecursionError, OverflowError, KeyError, TypeError):
        receipts = {}
    await asyncio.to_thread(settle, store, token, rows, receipts)
    if len(receipts) != len(rows):
        emit({"event": "delivery_incomplete", "attempted": len(rows), "accepted": len(receipts)}, "WARN")
        # Slow down on total failure even when there is a large backlog of fresh rows.
        if not receipts:
            return 0
    return len(rows)


async def run():
    tenant, production = installation("relay")
    if not production:
        raise ValueError("Relay requires a production writer")
    url = validate_url(os.environ["RB_RELAY_URL"])
    dsn = os.environ["RB_DATABASE"]
    verify_database(dsn)
    context = tls_context()
    store = Store(dsn, tenant, True, initialize=False)
    try:
        async with httpx.AsyncClient(verify=context, timeout=5, trust_env=False) as client:
            while True:
                try:
                    count = await once(store, client, url)
                except Exception:
                    emit({"event": "relay_unavailable"}, "ERROR")
                    await asyncio.sleep(5)
                else:
                    if not count:
                        await asyncio.sleep(1)
    finally:
        store.close()


if __name__ == "__main__":
    os.environ["RB_MODE"] = "relay"
    configure_logging()
    try:
        asyncio.run(run())
    except Exception:
        emit({"event": "relay_start_failed"}, "ERROR")
        raise SystemExit(1) from None
