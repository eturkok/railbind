"""Run only in the two disposable PostgreSQL data directories from ci-postgres.sh."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
from pathlib import Path
import subprocess
import time

import psycopg
import pytest

from railbind.mcp_client import LEGACY
from test_production import configure, pair, simulate_upstreams


def wait_for_replay(primary, replica):
    with psycopg.connect(primary, autocommit=True) as source, psycopg.connect(replica, autocommit=True) as copy:
        assert copy.execute("SELECT pg_is_in_recovery()").fetchone() == (True,)
        lsn = source.execute("SELECT pg_current_wal_flush_lsn()").fetchone()[0]
        for _ in range(200):
            if copy.execute("SELECT pg_last_wal_replay_lsn() >= %s::pg_lsn", (lsn,)).fetchone()[0]:
                return
            time.sleep(0.1)
    raise AssertionError("Standby did not replay the primary commit")


def chat(client):
    return client.post("/v1/chat/completions", json={"model": "assistant",
                       "messages": [{"role": "user", "content": "Hello"}]})


def tool(client):
    return client.post("/v1/mcp/operations", headers={"MCP-Protocol-Version": LEGACY},
                       json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                             "params": {"name": "status", "arguments": {}}})


def exercise_pool(a, b, writer):
    """Observe pool reuse under concurrent TLS requests using stubbed model transports."""
    with psycopg.connect(writer) as conn:
        start_count = conn.execute("SELECT count(*) FROM events").fetchone()[0]

    initial = [rt.app.state.store.pool.stats().get("connections_num", 0) for rt in (a, b)]

    def one(i):
        site = (a, b)[i % 2]
        t0 = time.perf_counter()
        reply = chat(site)
        duration = time.perf_counter() - t0
        assert reply.is_success and reply.headers["X-RailBind-Site"] == ("dc-a", "dc-b")[i % 2]
        return duration * 1000

    with ThreadPoolExecutor(max_workers=8) as threads:
        samples = sorted(threads.map(one, range(200)))
    with psycopg.connect(writer) as conn:
        count = start_count + len(samples)
        assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == count
        assert conn.execute("""SELECT count(*) FROM events e JOIN rb_outbox o
                            ON o.kind='decision' AND o.ref=e.trace
                            WHERE o.digest=encode(sha256(convert_to(o.payload, 'UTF8')), 'hex')"""
                            ).fetchone()[0] == count
    pools = [rt.app.state.store.pool.stats() for rt in (a, b)]
    created = [p["connections_num"] - n for p, n in zip(pools, initial, strict=True)]
    assert all(0 < p["pool_size"] <= 8 for p in pools) and max(created) < 50
    return {"requests": len(samples), "audited": len(samples), "journaled": len(samples), "concurrency": 8,
            "p95_ms": round(samples[189], 2), "p99_ms": round(samples[197], 2),
            "connections_created": created}


def return_to_first_host(temp, source, destination, runtimes, checkpoint):
    # Rebuild a NEW standby from the promoted node. Never restart the stale data directory.
    rebuilt = temp / "rebuilt"
    subprocess.run(["pg_basebackup", "--checkpoint=fast", "-D", str(rebuilt), "-X", "stream", "-R",
                    "-h", str(temp), "-p", "55439", "-U", "ci_owner"], check=True)
    subprocess.run(["pg_ctl", "-D", str(rebuilt), "-l", str(temp / "rebuilt.log"), "-o",
                    f"-p 55438 -k {temp} -h 127.0.0.1 -c ssl=on -c hot_standby=on", "-w", "start"], check=True)
    wait_for_replay(source, destination)
    started = time.monotonic()
    subprocess.run(["pg_ctl", "-D", str(temp / "standby"), "-m", "fast", "-w", "stop"], check=True)
    subprocess.run(["pg_ctl", "-D", str(rebuilt), "-w", "promote"], check=True)
    for runtime in runtimes:
        for _ in range(8):
            health = runtime.get("/health")
            if health.is_success:
                break
            time.sleep(.25)
        assert health.is_success and health.json()["catalog_sha256"] == checkpoint["catalog_sha256"]
        assert chat(runtime).is_success
    return round(time.monotonic() - started, 3)


def main():
    if os.environ.get("RAILBIND_DISPOSABLE_CI") != "1":
        raise SystemExit("Use scripts/ci-postgres.sh")
    temp = Path(os.environ["PGHOST"])
    assert (temp / "railbind-disposable").is_file()
    primary, standby = "127.0.0.1:55438", "127.0.0.1:55439"
    writer = os.environ["CI_RUNTIME_DSN"]
    replica = writer.replace(primary, standby)
    assert writer != replica

    with pytest.MonkeyPatch.context() as patch, ExitStack() as clients:
        configure(patch)
        calls = simulate_upstreams(patch)
        stacks = []
        for name, hosts in (("dc-a", f"{primary},{standby}"), ("dc-b", f"{standby},{primary}")):
            patch.setenv("RB_SITE_ID", name)
            patch.setenv("RB_MIN_CATALOG_REVISION", "9")
            stacks.append(clients.enter_context(pair(
                os.environ["CI_ADMIN_DSN"].replace(primary, hosts), writer.replace(primary, hosts))))
        (admin_a, a), (admin_b, b) = stacks
        before = a.get("/health").json()
        assert before["revision"] == 9 and before["site"] == "dc-a"
        assert b.get("/health").json()["catalog_sha256"] == before["catalog_sha256"]
        assert chat(a).is_success and tool(b).is_success
        report = {"scope": "Local TLS PostgreSQL with simulated models and tools",
                  "before": exercise_pool(a, b, os.environ["CI_ADMIN_DSN"])}
        # Isolate A from the writer, leaving a reachable read-only replica.
        store = a.app.state.store
        old, store.dsn = store.dsn, replica
        count = len(calls)
        assert a.get("/live").is_success and a.get("/health").status_code == 503
        assert chat(a).status_code == tool(a).status_code == 503 and len(calls) == count
        assert chat(b).is_success
        store.dsn = old
        assert a.get("/health").is_success
        print("Two active sites passed. A standby-only site rejected LLM and MCP before dispatch.")

        change = {"kind": "guardrail", "revision": 9, "family": "failover", "name": "Failover",
                  "policies": ["base@1"]}
        assert admin_a.post("/api/action", json=change).is_success
        assert admin_b.post("/api/action", json=change).status_code == 409
        checkpoint = b.get("/health").json()
        assert checkpoint["revision"] == 10
        wait_for_replay(writer, replica)
        # Stop the old writer first. A database manager performs this in production.
        start = time.monotonic()
        subprocess.run(["pg_ctl", "-D", str(temp / "db"), "-m", "fast", "-w", "stop"], check=True)
        count = len(calls)
        for runtime in (a, b):
            assert runtime.get("/live").is_success and runtime.get("/health").status_code == 503
            assert tool(runtime).status_code == 503
        assert len(calls) == count
        subprocess.run(["pg_ctl", "-D", str(temp / "standby"), "-w", "promote"], check=True)
        for runtime in (a, b):
            state = runtime.get("/health").json()
            assert state["catalog_sha256"] == checkpoint["catalog_sha256"]
            assert chat(runtime).is_success
        report["failover_drill_seconds"] = round(time.monotonic() - start, 3)
        assert tool(a).is_success and calls.count("192.0.2.22") == 2
        assert admin_b.post("/api/action", json={**change, "revision": 10}).is_success
        assert a.get("/health").json()["revision"] == b.get("/health").json()["revision"] == 11
        events = admin_a.get("/api/state").json()["events"]
        assert {e.get("site") for e in events if e.get("site")} == {"dc-a", "dc-b"}
        print("Fenced promotion passed. Both running sites reconnected, revision 11, no MCP replay.")
        report["failback_drill_seconds"] = return_to_first_host(
            temp, replica, writer, (a, b), a.get("/health").json())
        assert calls.count("192.0.2.22") == 2
        report["after"] = exercise_pool(a, b, os.environ["CI_ADMIN_DSN"])
        print("Verified failback:", json.dumps(report))
        Path("reports").mkdir(exist_ok=True)
        Path("reports/postgres-drill.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
