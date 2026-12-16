"""Runtime routes for application decisions and AI Gateway chat requests."""
import json
import time

from fastapi.responses import StreamingResponse

from fastapi import APIRouter, Response
from starlette.concurrency import run_in_threadpool

from . import documents
from .contracts import Chat, Check, Decision, DocumentChat, Fault
from .engine import Run
from .runtime import Runtime
from .store import Store


def frames(data):
    # Only fully checked, durably audited responses enter this generator.
    choice = data["choices"][0]
    base = {k: data[k] for k in ("id", "created", "model")}
    base["object"] = "chat.completion.chunk"

    def frame(delta, finish=None):
        value = {**base, "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}
        return "data: " + json.dumps(value, ensure_ascii=False) + "\n\n"

    yield frame({"role": "assistant"})
    message = choice["message"]
    text = message.get("content") or ""
    for i in range(0, len(text), 64):
        yield frame({"content": text[i:i + 64]})
    for i, call in enumerate(message.get("tool_calls", [])):
        yield frame({"tool_calls": [{"index": i, **call}]})
    yield frame({}, choice["finish_reason"])
    yield "data: [DONE]\n\n"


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

    @router.post("/documents/chat")
    async def document_chat(body: DocumentChat):
        run = await resolve(body.model, "proxy")
        profile = run.plan.get("embedding")
        if not profile:
            raise Fault("DOCUMENT_POLICY_REQUIRED")

        async def answer():
            pieces = documents.chunks(await documents.prepare(body))
            return await run.document_chat(body.text, pieces, profile, body.language)

        result = await run.execute(answer(), store)
        if result is None:
            raise Fault("POLICY_BLOCKED", 403, run.event["trace_id"])
        return {"trace_id": run.event["trace_id"], "answer": result[0], "sources": run.event["sources"]}

    @router.post("/chat/completions", responses={200: {"content": {"text/event-stream": {}}}})
    async def proxy(body: Chat, response: Response):
        run = await resolve(body.model, "proxy")
        messages = [m.model_dump(exclude_none=True) for m in body.messages]
        options = body.model_dump(include={"temperature", "max_tokens", "tools"}, exclude_none=True)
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
                "message": text if finish == "tool_calls" else {"role": "assistant", "content": text},
            }],
        }
        if usage is not None:
            data["usage"] = usage
        if body.stream:
            return StreamingResponse(frames(data), media_type="text/event-stream",
                                     headers={"X-Trace-Id": trace, "X-Accel-Buffering": "no"})
        return data

    return router
