"""Runtime routes for application decisions and MaaS chat requests."""
import time

from fastapi import APIRouter, Response
from starlette.concurrency import run_in_threadpool

from .contracts import Chat, Check, Decision, Fault
from .engine import Run
from .runtime import Runtime
from .store import Store


def runtime_router(runtime: Runtime, store: Store) -> APIRouter:
    router = APIRouter(prefix="/v1", tags=["Runtime"])

    async def resolve(target: str, origin: str) -> Run:
        rev, routes = await run_in_threadpool(runtime.snapshot)
        if target not in routes:
            raise Fault("UNKNOWN_TARGET")
        route_mode, plan = routes[target]
        if route_mode == "MCP":
            raise Fault("TARGET_TYPE_MISMATCH")
        if origin == "proxy" and route_mode in ("Karar API’si", "Decision API"):
            raise Fault("EVALUATE_ONLY")
        run = Run(target, plan, origin)
        run.event["revision"] = rev
        return run

    @router.post("/evaluate", response_model=Decision)
    async def evaluate(body: Check):
        run = await resolve(body.target, "evaluate")
        await run.execute(run.check(body.stage, body.text), store)
        return {key: run.event[key] for key in Decision.model_fields}

    @router.post("/chat/completions")
    async def proxy(body: Chat, response: Response):
        run = await resolve(body.model, "proxy")
        messages = [m.model_dump() for m in body.messages]
        options = body.model_dump(include={"temperature", "max_tokens"}, exclude_none=True)
        result = await run.execute(run.chat(messages, options=options), store)
        trace = run.event["trace_id"]
        if result is None:
            raise Fault("POLICY_BLOCKED", 403, trace)
        text, usage, finish = result
        response.headers["X-Trace-Id"] = trace
        data = {
            "id": f"chatcmpl-{trace}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": body.model,
            "choices": [{
                "index": 0,
                "finish_reason": finish,
                "message": {"role": "assistant", "content": text},
            }],
        }
        if usage is not None:
            data["usage"] = usage
        return data

    return router
