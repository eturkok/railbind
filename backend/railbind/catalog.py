"""Immutable versions, conflict resolution and per-target history."""
from copy import deepcopy
from time import time
from .contracts import Fault
from .correlation import request_id


def find(items, key, error="NOT_FOUND"):
    for item in items:
        if item["id"] == key:
            return item
    raise Fault(error)


def resolve_binding(state, binding):
    """Expand a pinned guardrail once. Do not permit policy overrides on named versions."""
    if ref := binding.get("guardrail"):
        saved = find(state.get("guardrails", []), ref, "UNKNOWN_GUARDRAIL")
        if binding.get("policies") and binding["policies"] != saved["policies"]:
            raise Fault("GUARDRAIL_MISMATCH")
        return {**binding, "policies": list(saved["policies"])}
    return binding


def selected_policies(state, refs):
    if len({ref.split("@")[0] for ref in refs}) != len(refs):
        raise Fault("VERSION_CONFLICT")
    return [find(state["policies"], ref, "UNKNOWN_POLICY") for ref in refs]


def validate_mode(mode, binding):
    if (mode == "MCP") != (binding.get("tool_guardrails") is not None):
        raise Fault("TARGET_TYPE_MISMATCH")


def compile_binding(state, binding):
    binding = resolve_binding(state, binding)
    roles = {}
    overrides = binding.get("tool_guardrails")
    is_mcp = overrides is not None
    if is_mcp:
        server = find(state.get("mcp_servers", []), binding["guarded"], "UNKNOWN_MCP")
        if not set(overrides) <= {tool["name"] for tool in server["tools"]}:
            raise Fault("UNKNOWN_TOOL")
        roles["guarded"] = server
    for role in (("guardian",) if is_mcp else ("guardian", "guarded")):
        model = find(state["models"], binding[role], "UNKNOWN_MODEL")
        if model["role"].lower() != role:
            raise Fault("ROLE_MISMATCH")
        roles[role] = model
    merged, instructions = {}, []
    for policy in selected_policies(state, binding["policies"]):
        if instruction := policy.get("instruction"):
            if roles["guardian"]["profile"] not in {"json-chat", "local"}:
                raise Fault("STRUCTURED_GUARDIAN_REQUIRED")
            instructions.append({"id": policy["id"], **instruction})
        for rule in policy["rules"]:
            if is_mcp and rule["code"] in ("SOURCE_REQUIRED", "UNSUPPORTED_ANSWER"):
                raise Fault("MCP_DOCUMENT_RULE")
            key = rule["stage"], rule["code"]
            if key not in merged or rule["action"] == "block":
                merged[key] = rule
    plan = {**roles, "rules": list(merged.values()), "versions": binding["policies"],
            "guardrail": binding.get("guardrail"), "instructions": instructions}
    if is_mcp:
        # A tool override replaces the guardrail, never the destination, Guardian or route.
        compiled = {}
        for ref in set(overrides.values()):
            compiled[ref] = compile_binding(state, {
                "guardian": binding["guardian"], "guarded": binding["guarded"],
                "guardrail": ref, "tool_guardrails": {},
            })
        plan["tool_plans"] = {name: compiled[ref] for name, ref in overrides.items()}
    return plan


def apply(state, command):
    if state["revision"] != command.revision:
        raise Fault("STALE_REVISION", 409)
    current = deepcopy(state)
    kind = command.kind
    if kind == "policy":
        family = [p for p in current["policies"] if p["id"].split("@")[0] == command.family]
        key = f"{command.family}@{len(family)+1}"
        if len({(r.stage, r.code) for r in command.rules}) != len(command.rules):
            raise Fault("DUPLICATE_RULE")
        fields = command.model_dump(include={"rules", "category", "instruction"}, exclude_none=True)
        current["policies"].append({"id": key, "builtin": bool(family and family[0].get("builtin")),
                                    "name": family[0]["name"] if family else command.name, **fields})
    elif kind == "guardrail":
        selected_policies(current, command.policies)
        guardrails = current.setdefault("guardrails", [])
        versions = [g for g in guardrails if g["id"].split("@")[0] == command.family]
        key = f"{command.family}@{len(versions)+1}"
        guardrails.append({"id": key, "name": versions[0]["name"] if versions else command.name,
                           "policies": list(command.policies)})
    elif kind == "mcp":
        key = command.server.id
        servers = current.setdefault("mcp_servers", [])
        if any(server["id"] == key for server in servers):
            raise Fault("ALREADY_EXISTS", 409)
        if not command._discovered:
            raise Fault("NO_MCP_TOOLS")
        servers.append({**command.server.model_dump(), "tools": command._discovered})
    elif kind == "model":
        key = command.model.id
        if any(m["id"] == key for m in current["models"]):
            raise Fault("ALREADY_EXISTS", 409)
        current["models"].append(command.model.model_dump())
    else:
        key = command.target
        if kind == "target":
            if any(t["id"] == key for t in current["targets"]):
                raise Fault("ALREADY_EXISTS", 409)
            target = {"id": key, "name": command.name, "mode": command.mode, "history": []}
            current["targets"].append(target)
        else:
            target = find(current["targets"], key, "UNKNOWN_TARGET")
        if kind == "rollback":
            if not target["history"]:
                raise Fault("NO_HISTORY")
            target["active"] = target["history"].pop()
        else:
            binding = resolve_binding(current, command.binding.model_dump(exclude_none=True))
            if kind == "bind":
                if target["active"] == binding:
                    raise Fault("NO_CHANGE")
                target["history"].append(target["active"])
            target["active"] = binding
        validate_mode(target["mode"], target["active"])
        compile_binding(current, target["active"])
    current["revision"] += 1
    current["changes"].insert(0, {"revision": current["revision"], "kind": kind, "ref": key,
                                   "at": int(time() * 1000)})
    return current


def validate_production(plan):
    """Check both previews and activated packages against the same minimum requirements."""
    from .models import pinned_ip
    for role in ("guardian", "guarded"):
        if plan[role]["profile"] == "local":
            raise Fault("LOCAL_PROFILE_DENIED", 422)
        pinned_ip(plan[role])
    for override in plan.get("tool_plans", {}).values():
        validate_production(override)
    for stage in ("input", "output"):
        rule_blocks = any(r["action"] == "block" and r["stage"] == stage for r in plan["rules"])
        text_blocks = any(i["action"] == "block" and stage in i["stages"] for i in plan.get("instructions", []))
        if not (rule_blocks or text_blocks):
            raise Fault("MANDATORY_CHECK_REQUIRED", 422)


def publish(state, command, production=False):
    """Atomically validate and publish a gateway-admitted change."""
    if command.revision != state["revision"]:
        raise Fault("STALE_REVISION", 409)
    updated = materialize(state, command)
    if production:
        for item in updated["targets"]:
            validate_production(compile_binding(updated, item["active"]))
    if trace := request_id.get():
        updated["changes"][0]["request_id"] = trace
    return updated


def materialize(state, command):
    if command.kind != "batch":
        return apply(state, command)
    updated = deepcopy(state)
    new = resolve_binding(updated, command.binding.model_dump(exclude_none=True))
    compile_binding(updated, new)
    changed = False
    for key in command.targets:
        target = find(updated["targets"], key, "UNKNOWN_TARGET")
        validate_mode(target["mode"], new)
        if target["active"] != new:
            target["history"].append(target["active"])
            target["active"] = new
            changed = True
    if not changed:
        raise Fault("NO_CHANGE")
    updated["revision"] += 1
    updated["changes"].insert(0, {"revision": updated["revision"], "kind": "batch",
                                   "ref": ", ".join(command.targets), "at": int(time()*1000)})
    return updated
