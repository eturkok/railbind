"""Open-loop, synthetic local ASGI regression. Excludes network, TLS and inference latency."""
import argparse
import asyncio
import os
from hashlib import sha256
import json
from pathlib import Path
import platform
import sys
import tempfile
from time import perf_counter
from math import ceil

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"backend"))
from railbind.api import create_app


def source_hash():
    package = Path(__file__).resolve().parents[1] / "backend" / "railbind"
    digest = sha256()
    for path in sorted([*package.glob("*.py"), package / "seed.json"]):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


async def run(seconds, rate, two_sites=False):
    fingerprint = source_hash()
    with tempfile.TemporaryDirectory() as folder:
        from contextlib import AsyncExitStack
        apps = {}
        for site in (("dc-a", "dc-b") if two_sites else ("local",)):
            if two_sites:
                os.environ["RB_SITE_ID"] = site
            app = apps[site] = create_app(Path(folder)/"test.db", mode="runtime")
        os.environ.pop("RB_SITE_ID", None)
        sites = list(apps)
        timings, late = [], []
        errors = 0
        async with AsyncExitStack() as stack:
            clients = {}
            for name, service in apps.items():
                transport = httpx.ASGITransport(app=service, client=("127.0.0.1", 1000))
                clients[name] = await stack.enter_async_context(
                    httpx.AsyncClient(transport=transport, base_url="http://localhost"))
            async def one(index, scheduled):
                nonlocal errors
                t0 = perf_counter()
                late.append((t0-scheduled)*1000)
                text, expected = [("Hello",200),("test@example.org",403),("Output test",403),("Merhaba",200)][index%4]
                site = sites[(index // 4) % len(sites)]
                response = await clients[site].post("/v1/chat/completions",json={
                    "model":"staff-chat","messages":[{"role":"user","content":text}]})
                timings.append((perf_counter()-t0)*1000)
                if response.status_code != expected or (two_sites and response.headers.get("X-RailBind-Site") != site):
                    errors += 1
            start = perf_counter()
            async with asyncio.TaskGroup() as group:
                for index in range(seconds*rate):
                    due = start + index/rate
                    await asyncio.sleep(max(0,due-perf_counter()))
                    group.create_task(one(index,due))
            duration = perf_counter()-start

        with app.state.store.connect() as db:
            audited = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            journaled = db.execute("""SELECT COUNT(*) FROM events e JOIN rb_outbox o
                                      ON o.kind='decision' AND o.ref=e.trace
                                      WHERE o.digest=rb_sha256(o.payload)""").fetchone()[0]

        def percentile(a, q):
            return round(sorted(a)[ceil(len(a) * q) - 1], 3)

        if fingerprint != source_hash():
            raise SystemExit("Runtime changed during benchmark")
        report = {"version":app.version, "backend_sha256": fingerprint, "sites": sites, "audited":audited,"journaled":journaled,"kind":"ASGI runtime + SQLite + local fixtures","python":platform.python_version(),
                  "requests":len(timings),"expected_rate":rate,"seconds":round(duration,2),
                  "unexpected_responses":errors, "schedule_lag_p95_ms":percentile(late,.95),
                  **{f"p{p}_ms":percentile(timings,p/100) for p in [50,95,99]}}
        print(json.dumps(report,indent=2))
        if errors or report["p95_ms"] > 100 or audited != len(timings) or journaled != audited:
            raise SystemExit(1)


if __name__ == "__main__":
    for key in list(os.environ):
        if key.startswith("RB_"):
            del os.environ[key]
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds",type=int,default=900)
    parser.add_argument("--rate",type=int,default=20)
    parser.add_argument("--two-sites", action="store_true")
    args = parser.parse_args()
    if args.seconds < 1 or args.rate < 1:
        parser.error("Specify positive seconds and rate")
    asyncio.run(run(args.seconds, args.rate, args.two_sites))
