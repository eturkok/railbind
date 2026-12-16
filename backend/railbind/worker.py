"""Private scanner/decoder service. Never saves file contents to disk."""
import asyncio
from pathlib import Path
import os
import struct
import sys

from fastapi import FastAPI, Request, Response

LIMIT = 5 << 20


async def scan(payload):
    writer = None
    try:
        async with asyncio.timeout(12):
            reader, writer = await asyncio.open_connection(os.environ["RB_CLAMD_HOST"], 3310)
            writer.write(b"zINSTREAM\x00")
            for i in range(0, len(payload), 65536):
                chunk = payload[i:i+65536]
                writer.write(struct.pack(">I", len(chunk))+chunk)
                await writer.drain()
            writer.write(struct.pack(">I", 0))
            await writer.drain()
            answer = await reader.readuntil(b"\x00")
            return answer == b"stream: OK\x00"
    finally:
        if writer:
            writer.close()


async def parse(kind, payload):
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-I", "-B", str(Path(__file__).with_name("extract.py")), kind,
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        env={"LANG":"C.UTF-8"})
    try:
        output, _ = await asyncio.wait_for(process.communicate(payload), timeout=9)
        if process.returncode or not output:
            return None
        return output
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


def create_worker():
    if not os.getenv("RB_CLAMD_HOST"):
        raise ValueError("Configure scanner host")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    slots = asyncio.Semaphore(2)

    @app.get("/live")
    async def live():
        return {"status":"ok"}

    @app.get("/health")
    async def health():
        try:
            if await scan(b"RailBind readiness"):
                return {"status":"ok"}
        except Exception:
            pass
        return Response(status_code=503)

    @app.post("/extract/{kind}")
    async def extract(kind: str, request: Request):
        if kind not in ("txt","pdf"):
            return Response(status_code=422)
        if slots.locked():
            return Response(status_code=429)
        async with slots:
            try:
                payload = bytearray()
                async for part in request.stream():
                    if len(payload)+len(part) > LIMIT:
                        return Response(status_code=413)
                    payload.extend(part)
                if not payload or not await scan(payload):
                    return Response(status_code=422)
                output = await parse(kind, payload)
                if not output:
                    return Response(status_code=422)
                return Response(output, media_type="text/plain", headers={"Cache-Control":"no-store"})
            except Exception:
                return Response(status_code=503)
    return app
