"""Gateway-facing configuration and testing endpoints."""
from hashlib import sha256
import json
import time

from fastapi import APIRouter
from starlette.concurrency import run_in_threadpool

from . import journal, documents, mcp_client, models
from .bundles import export_bundle, plan_id, signature
from .catalog import find, publish
from .contracts import Action, AuditLookup, Promote, Draft, DraftRef, Fault, Trial
from .playground import run_trial
from .store import Store


def management_router(store: Store, days: int, mode: str) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["Management"])

    @router.get("/state")
    def state():
        return {
            "catalog": store.read(),
            "events": store.events(),
            "drafts": store.drafts(),
            "session": {
                "tenant": store.tenant,
                **({"site": store.site.name} if store.site else {}),
                "production": store.production,
                "files": documents.enabled(),
                "retention": days,
                "mode": mode,
            },
        }

    @router.post("/audit/lookup")
    def audit_lookup(query: AuditLookup):
        return journal.lookup(store, query.identifier)

    @router.get("/audit/status")
    def audit_status():
        return store.audit_status()

    @router.get("/metrics")
    def metrics(hours: int = 24, target: str = ""):
        if hours not in (1, 24, 168):
            raise Fault("INVALID_PERIOD")
        if target:
            find(store.read()["targets"], target)
        end = int(time.time() * 1000) + 1
        buckets = 42 if hours == 168 else 48
        return store.metrics(end - hours * 3_600_000, end, buckets, target)

    @router.post("/drafts")
    def save_draft(body: Draft):
        return store.save_draft(body)

    @router.post("/drafts/discard")
    def discard_draft(body: DraftRef):
        return store.discard_draft(body)

    async def discover(server_id, revision):
        current = await run_in_threadpool(store.read)
        if current["revision"] != revision:
            raise Fault("STALE_REVISION", 409)
        server = find(current.get("mcp_servers", []), server_id, "UNKNOWN_MCP")
        if server["profile"] != "mcp":
            raise Fault("LOCAL_PROFILE_DENIED")
        tools = sorted(await mcp_client.discover(server), key=lambda t: t["name"])
        digest = sha256(json.dumps(tools, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        return {"tools": tools, "sha256": digest, "revision": revision}

    @router.post("/mcp/{server_id}/preview")
    async def preview(server_id: str, revision: int):
        return await discover(server_id, revision)

    @router.get("/bundles/{guardrail}")
    def bundle(guardrail: str):
        return export_bundle(store.read(), guardrail).model_dump(exclude_none=True)

    @router.post("/bundles/plan")
    def plan(command: Promote):
        state = store.read()
        receipt = plan_id(store.tenant, command)
        try:
            updated = publish(state, command, store.production)
        except Fault as exc:
            if exc.code != "NO_CHANGE":
                raise
            return {"plan": receipt, "revision": state["revision"], "sha256": signature(command.bundle), "changed": False}
        return {"plan": receipt, "revision": state["revision"], "changed": True,
                **{k: v for k, v in updated["changes"][0].items()
                   if k in {"ref", "sha256", "assignments", "new_guardrail", "new_policies"}}}

    @router.post("/action")
    async def action(command: Action):
        if command.kind == "mcp":
            command._discovered = await mcp_client.discover(command.server.model_dump())
        if command.kind == "refresh_mcp":
            result = await discover(command.server_id, command.revision)
            if result["sha256"] != command.expected_sha256:
                raise Fault("MCP_SCHEMA_CHANGED", 409)
            command._discovered = result["tools"]
        if command.kind == "model":
            await models.verify(command.model.model_dump())
        return await run_in_threadpool(store.change, command)

    @router.post("/verify/{model_id}")
    async def verify(model_id: str):
        current = await run_in_threadpool(store.read)
        model = find(current["models"], model_id)
        await models.verify(model)
        return {"status": "ok", "local": model["profile"] == "local"}

    @router.post("/test")
    async def test(trial: Trial):
        return await run_trial(store, trial)

    return router
