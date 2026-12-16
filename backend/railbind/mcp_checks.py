"""Identical policy checks for the live gateway and side-effect-free Playground rehearsal."""
import json
from time import perf_counter

from starlette.concurrency import run_in_threadpool

from . import mcp_client
from .contracts import Fault
from .engine import Run, ms


def serialize(value):
    return json.dumps(value, allow_nan=False, ensure_ascii=False, separators=(",", ":"))


async def tool_call(run: Run, name: str, arguments: dict, sample_result: str | None = None, *, store=None):
    plan, event = run.plan, run.event
    simulation = sample_result is not None
    event.update(tool_called=False, simulation=simulation)
    # Gateway controls access. Unmapped tools always use the route's default checks.
    override = plan["tool_plans"].get(name)
    if override:
        plan = run.plan = override
        event.update(guardrail=plan["guardrail"], policy_versions=plan["versions"])
    event["policy_scope"] = "tool" if override else "route"
    if any(item["name"] == name for item in plan["guarded"]["tools"]):
        event["tool"] = name
    request = serialize({"name": name, "arguments": arguments})
    if len(request) > 32000:
        raise Fault("INVALID_SIZE")
    example = next(iter(arguments.values())) if len(arguments) == 1 else None
    if not await run.check("input", request, example=example):
        return None

    start = perf_counter()
    if simulation:
        result = {"content": [{"type": "text", "text": sample_result}], "isError": False}
    else:
        try:
            await run_in_threadpool(store.intent, event)
        except Exception:
            from .telemetry import audit_failure
            audit_failure(store, event, "intent")
            raise Fault("AUDIT_UNAVAILABLE", 503) from None
        event["tool_called"] = True
        result = await mcp_client.invoke(plan["guarded"], name, arguments)
    event["steps"].append({"stage": "tool", "decision": "allow", "codes": [], "ms": ms(start)})
    # Evaluate the entire visible return value, including structured fields and tool errors.
    text = serialize({"name": name, "result": result})
    if len(text) > 64000:
        raise Fault("UNSUPPORTED_TOOL_RESULT", 503)
    example = None
    if "structuredContent" not in result and len(result["content"]) == 1:
        example = result["content"][0]["text"]
    if any(r["stage"] == "context" for r in plan["rules"]) or any(
        "context" in item["stages"] for item in plan["instructions"]
    ):
        if not await run.check("context", text, True, example=example):
            return None
    if not await run.check("output", text, example=example):
        return None
    return result
