"""Portable guardrails. Credentials, model URLs and live bindings stay in each environment."""
from copy import deepcopy
from hashlib import sha256
import json
from time import time

from .contracts import AddGuardrail, AddPolicy, Bundle, Fault


def export_bundle(state, ref):
    from .catalog import find

    def fields(obj):
        family, version = obj["id"].split("@")
        return {"family": family, "version": int(version), "name": obj["name"]}

    guardrail = find(state.get("guardrails", []), ref, "UNKNOWN_GUARDRAIL")
    policies = []
    for key in guardrail["policies"]:
        policy = find(state["policies"], key)
        policies.append({**fields(policy), "rules": policy["rules"], "category": policy.get("category", "General"),
                         "instruction": policy.get("instruction")})
    return Bundle(apiVersion="railbind/v1", **fields(guardrail), policies=policies)


def signature(bundle):
    raw = json.dumps(bundle.model_dump(exclude_none=True), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256(raw.encode()).hexdigest()


def plan_id(tenant, command):
    # Bind the operator's review to the complete destination list and revision.
    value = {"tenant": tenant, "revision": command.revision, "targets": sorted(command.targets),
             "bundle": signature(command.bundle)}
    return sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def promote(state, command):
    from .catalog import apply, compile_target, find

    updated = deepcopy(state)
    bundle = command.bundle
    added, refs, assignments = [], [], []
    for spec in bundle.policies:
        key = f"{spec.family}@{spec.version}"
        refs.append(key)
        if any(p["id"] == key for p in updated["policies"]):
            continue
        action = AddPolicy(kind="policy", revision=updated["revision"], **spec.model_dump(exclude={"version"}))
        updated = apply(updated, action)
        if updated["policies"][-1]["id"] != key:
            raise Fault("VERSION_GAP", 409)
        added.append(key)

    ref = f"{bundle.family}@{bundle.version}"
    new = not any(g["id"] == ref for g in updated.get("guardrails", []))
    if new:
        updated = apply(updated, AddGuardrail(kind="guardrail", revision=updated["revision"],
                                             family=bundle.family, name=bundle.name, policies=refs))
        if updated["guardrails"][-1]["id"] != ref:
            raise Fault("VERSION_GAP", 409)
    if export_bundle(updated, ref) != bundle:
        raise Fault("VERSION_CONFLICT", 409)

    for route in command.targets:
        target = find(updated["targets"], route, "UNKNOWN_TARGET")
        old = target["active"]
        if old.get("guardrail") == ref:
            continue
        target["history"].append(old)
        target["active"] = {**old, "guardrail": ref, "policies": refs}
        target.pop("shadow", None)
        compile_target(updated, target)
        assignments.append({"target": route, "previous": old.get("guardrail"), "policies": old["policies"]})

    if not (added or new or assignments):
        raise Fault("NO_CHANGE", 409)
    # Only one externally visible revision and one audit record, even across many routes.
    updated["revision"] = state["revision"] + 1
    change = {"revision": updated["revision"], "kind": "promote", "ref": ref,
              "sha256": signature(bundle), "new_policies": added, "new_guardrail": new,
              "assignments": assignments, "at": int(time() * 1000)}
    updated["changes"] = [change, *state["changes"]]
    return updated
