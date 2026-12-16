"""Compare assignments against a single catalog snapshot without changing active traffic."""
from uuid import uuid4

from starlette.concurrency import run_in_threadpool

from . import documents
from .catalog import compile_binding, find, validate_mode, validate_production
from .mcp_checks import tool_call
from .wire_json import decode
from .contracts import Fault, Trial
from .engine import Run
from .store import Store


def requires_source(plan: dict) -> bool:
    return any(
        rule["code"] == "SOURCE_REQUIRED" and rule["action"] == "block"
        for rule in plan["rules"]
    )


async def run_trial(store: Store, trial: Trial) -> list[dict]:
    current = await run_in_threadpool(store.read)
    if trial.revision != current["revision"]:
        raise Fault("STALE_REVISION", 409)
    target = find(current["targets"], trial.target, "UNKNOWN_TARGET")
    plans = [compile_binding(current, target["active"])]
    if trial.candidate:
        candidate = trial.candidate.model_dump(exclude_none=True)
        validate_mode(target["mode"], candidate)
        plans.append(compile_binding(current, candidate))
    is_mcp = target["mode"] == "MCP"
    if is_mcp:
        if not trial.tool or not trial.sample_result or trial.document or trial.use_source:
            raise Fault("INVALID_MCP_TRIAL")
        try:
            arguments = decode(trial.text)
            if not isinstance(arguments, dict):
                raise ValueError
        except (ValueError, RecursionError, OverflowError):
            raise Fault("INVALID_MCP_TRIAL") from None
    elif trial.tool or trial.sample_result:
        raise Fault("TARGET_TYPE_MISMATCH")
    if store.production:
        if trial.use_source:
            raise Fault("SAMPLE_DISABLED")
        for plan in plans:
            validate_production(plan)

    pieces = None
    if trial.document:
        profile = find(current["models"], trial.embedding, "INVALID_EMBEDDING")
        if profile["profile"] != "embedding":
            raise Fault("INVALID_EMBEDDING")
        if not all(requires_source(plan) for plan in plans):
            raise Fault("DOCUMENT_POLICY_REQUIRED")
        pieces = documents.chunks(await documents.prepare(trial))
        if not pieces:
            raise Fault("INVALID_FILE")

    results = []
    comparison = uuid4().hex if trial.candidate else None
    for index, plan in enumerate(plans):
        run = Run(target["id"], plan, "playground")
        run.event.update(
            revision=current["revision"],
            variant="candidate" if index else "active",
        )
        if comparison:
            run.event["comparison_id"] = comparison
        if is_mcp:
            task = tool_call(run, trial.tool, arguments, trial.sample_result)
        elif pieces:
            task = run.document_chat(trial.text, pieces, profile, trial.language)
        else:
            task = run.chat(
                [{"role": "user", "content": trial.text}],
                trial.use_source,
                {"temperature": 0, "language": trial.language},
            )
        result = await run.execute(task, store)
        answer = (trial.sample_result if is_mcp else result[0]) if result else None
        results.append({"event": run.event, "answer": answer})
    return results
