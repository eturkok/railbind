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
    selected = [find(state["policies"], ref, "UNKNOWN_POLICY") for ref in refs]
    if any(item.get("archived") for item in selected):
        raise Fault("POLICY_ARCHIVED", 409)
    return selected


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
    merged, instructions, owners = {}, [], {}
    for policy in selected_policies(state, binding["policies"]):
        if instruction := policy.get("instruction"):
            if roles["guardian"]["profile"] not in {"json-chat", "local"}:
                raise Fault("STRUCTURED_GUARDIAN_REQUIRED")
            instructions.append({"id": policy["id"], **instruction})
        for rule in policy["rules"]:
            if is_mcp and rule["code"] in ("SOURCE_REQUIRED", "UNSUPPORTED_ANSWER"):
                raise Fault("MCP_DOCUMENT_RULE")
            key = rule["stage"], rule["code"]
            owners.setdefault(key, {})[policy["id"]] = rule["action"]
            if key not in merged or rule["action"] == "block":
                merged[key] = rule
    plan = {**roles, "owners": owners, "rules": list(merged.values()), "versions": binding["policies"],
            "guardrail": binding.get("guardrail"), "instructions": instructions}
    if binding.get("embedding"):
        profile = find(state["models"], binding["embedding"], "INVALID_EMBEDDING")
        if is_mcp or profile["role"] != "Embedding" or profile["profile"] != "embedding":
            raise Fault("INVALID_EMBEDDING")
        if not any(r["code"] == "SOURCE_REQUIRED" and r["action"] == "block" for r in plan["rules"]):
            raise Fault("DOCUMENT_POLICY_REQUIRED")
        plan["embedding"] = profile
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


def compile_target(state, target):
    validate_mode(target["mode"], target["active"])
    plan = compile_binding(state, target["active"])
    if shadow := target.get("shadow"):
        candidate = {"guarded": target["active"]["guarded"], "guardian": target["active"]["guardian"],
                     "guardrail": shadow["guardrail"]}
        if target["mode"] == "MCP":
            candidate["tool_guardrails"] = {}
        plan["shadow"] = compile_binding(state, candidate)
        plan["shadow_percent"] = shadow["percent"]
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
    elif kind == "archive":
        key = command.policy
        policy = find(current["policies"], key, "UNKNOWN_POLICY")
        if command.archived == policy.get("archived", False):
            raise Fault("NO_CHANGE")
        bindings = [b for t in current["targets"] for b in [t["active"], *t["history"]]]
        if command.archived and any(key in entry["policies"] for entry in [*bindings, *current.get("guardrails", [])]):
            raise Fault("POLICY_IN_USE", 409)
        policy["archived"] = command.archived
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
    elif kind == "refresh_mcp":
        key = command.server_id
        server = find(current.get("mcp_servers", []), key, "UNKNOWN_MCP")
        if not command._discovered:
            raise Fault("NO_MCP_TOOLS")
        if server["tools"] == command._discovered:
            raise Fault("NO_CHANGE")
        server["tools"] = command._discovered
        for item in current["targets"]:
            if item["mode"] == "MCP" and item["active"]["guarded"] == key:
                compile_target(current, item)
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
        if kind == "shadow":
            comparison = {"guardrail": command.guardrail, "percent": command.percent} if command.guardrail else None
            if comparison == target.get("shadow"):
                raise Fault("NO_CHANGE")
            target["shadow"] = comparison
        elif kind == "route_status":
            if command.enabled == target.get("enabled", True):
                raise Fault("NO_CHANGE")
            target["enabled"] = command.enabled
        elif kind == "rollback":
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
        if kind in ("bind", "rollback"):
            target.pop("shadow", None)
        compile_target(current, target)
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
    if "embedding" in plan:
        pinned_ip(plan["embedding"])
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
            validate_production(compile_target(updated, item))
    if trace := request_id.get():
        updated["changes"][0]["request_id"] = trace
    return updated


def materialize(state, command):
    if command.kind == "promote":
        from .bundles import promote
        return promote(state, command)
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
            target.pop("shadow", None)
            target["active"] = new
            changed = True
    if not changed:
        raise Fault("NO_CHANGE")
    updated["revision"] += 1
    updated["changes"].insert(0, {"revision": updated["revision"], "kind": "batch",
                                   "ref": ", ".join(command.targets), "at": int(time()*1000)})
    return updated
