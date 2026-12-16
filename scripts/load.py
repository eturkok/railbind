"""Open-loop, synthetic local ASGI regression. Excludes network, TLS and inference latency."""
import argparse
import asyncio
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


async def run(seconds, rate):
    with tempfile.TemporaryDirectory() as folder:
        app = create_app(Path(folder)/"test.db", mode="runtime")
        transport = httpx.ASGITransport(app=app, client=("127.0.0.1", 1000))
        timings, late = [], []
        errors = 0
        async with httpx.AsyncClient(transport=transport, base_url="http://localhost") as client:
            async def one(index, scheduled):
                nonlocal errors
                t0 = perf_counter()
                late.append((t0-scheduled)*1000)
                text, expected = [("Hello",200),("test@example.org",403),("Output test",403),("Merhaba",200)][index%4]
                response = await client.post("/v1/chat/completions",json={
                    "model":"staff-chat","messages":[{"role":"user","content":text}]})
                timings.append((perf_counter()-t0)*1000)
                if response.status_code != expected:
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

        def percentile(a, q):
            return round(sorted(a)[ceil(len(a) * q) - 1], 3)

        report = {"version":app.version, "audited":audited, "kind":"ASGI runtime + SQLite + local fixtures","python":platform.python_version(),
                  "requests":len(timings),"expected_rate":rate,"seconds":round(duration,2),
                  "unexpected_responses":errors, "schedule_lag_p95_ms":percentile(late,.95),
                  **{f"p{p}_ms":percentile(timings,p/100) for p in [50,95,99]}}
        print(json.dumps(report,indent=2))
        if errors or report["p95_ms"] > 100 or audited != len(timings):
            raise SystemExit(1)


if __name__ == "__main__":
    import os
    for key in list(os.environ):
        if key.startswith("RB_"):
            del os.environ[key]
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds",type=int,default=900)
    parser.add_argument("--rate",type=int,default=20)
    args = parser.parse_args()
    asyncio.run(run(args.seconds,args.rate))
