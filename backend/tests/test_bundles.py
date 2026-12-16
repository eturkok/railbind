from copy import deepcopy
import json
from pathlib import Path
import runpy

from fastapi.testclient import TestClient
import pytest

from railbind.api import create_app
from railbind.bundles import plan_id
from railbind.contracts import Promote

ROOT = Path(__file__).resolve().parents[2]
POLICY = {"name": "Contact", "family": "contact", "version": 1, "category": "Privacy", "rules": [
    {"code": "EMAIL_FOUND", "stage": stage, "action": "block"} for stage in ("input", "output")]}
BUNDLE = {"apiVersion": "railbind/v1", "name": "Support", "family": "support", "version": 1,
          "policies": [POLICY]}
COMMAND = {"kind": "promote", "revision": 1, "bundle": BUNDLE, "targets": ["staff-chat", "operations-tools"]}


@pytest.fixture()
def client(tmp_path):
    with TestClient(create_app(tmp_path / "catalog.db")) as client:
        yield client


def test_bundle_plan_apply_export_replay_and_rollback(client):
    plan = client.post("/api/bundles/plan", json=COMMAND).json()
    assert plan["new_policies"] == ["contact@1"] and plan["new_guardrail"]
    assert [item["target"] for item in plan["assignments"]] == COMMAND["targets"]
    assert client.get("/health").json()["revision"] == 1
    assert plan["plan"] != plan_id("other", Promote(**COMMAND))
    assert plan["plan"] != plan_id("local", Promote(**{**COMMAND, "targets": []}))
    current = client.post("/api/action", json=COMMAND).json()
    assert current["revision"] == 2 and len(current["changes"]) == 1
    for target in (current["targets"][0], current["targets"][-1]):
        assert target["active"]["policies"] == ["contact@1"] and target["active"]["guardrail"] == "support@1"
        assert target["history"][0]["guarded"] == target["active"]["guarded"]
    assert client.get("/api/bundles/support@1").json() == BUNDLE
    assert client.post("/api/action", json=COMMAND).status_code == 409
    assert client.post("/api/bundles/plan", json={**COMMAND, "revision": 2}).json()["changed"] is False
    conflict = deepcopy(COMMAND)
    conflict["revision"] = 2
    conflict["bundle"]["policies"][0]["rules"][0]["action"] = "monitor"
    assert client.post("/api/action", json=conflict).status_code == 409
    restored = client.post("/api/action", json={"kind": "rollback", "revision": 2, "target": "staff-chat"})
    assert restored.json()["targets"][0]["active"]["policies"] == ["base@1"]


@pytest.mark.parametrize("patch", [
    {"targets": ["staff-chat", "absent"]}, {"targets": ["staff-chat"] * 2},
    {"bundle": {**BUNDLE, "version": 2}}, {"bundle": {**BUNDLE, "endpoint": "unexpected"}},
    {"bundle": {**BUNDLE, "policies": [{**POLICY, "version": 2}]}},
])
def test_invalid_promotions_are_atomic(client, patch):
    assert client.post("/api/action", json={**COMMAND, **patch}).status_code in (409, 422)
    state = client.get("/api/state").json()["catalog"]
    assert state["revision"] == 1 and len(state["policies"]) == 3


def test_unassigned_policy_can_be_archived_and_restored(client):
    action = {"revision": 1, "kind": "archive", "policy": "base@1", "archived": True}
    assert client.post("/api/action", json=action).status_code == 409
    spec = {k: v for k, v in POLICY.items() if k != "version"}
    assert client.post("/api/action", json={"kind": "policy", "revision": 1, **spec}).is_success
    action.update(revision=2, policy="contact@1")
    assert client.post("/api/action", json=action).is_success
    assert client.post("/api/action", json={**COMMAND, "revision": 3}).status_code == 409
    assert client.post("/api/action", json={**action, "revision": 3, "archived": False}).is_success
    assert client.post("/api/action", json={**COMMAND, "revision": 4}).is_success


def test_analytics_do_not_confuse_monitor_and_block(client):
    monitoring = deepcopy(POLICY)
    monitoring["family"] = "observe"
    for rule in monitoring["rules"]:
        rule["action"] = "monitor"
    bundle = {**BUNDLE, "policies": [monitoring, POLICY]}
    assert client.post("/api/action", json={**COMMAND, "bundle": bundle}).is_success
    assert client.post("/v1/evaluate", json={"target": "staff-chat", "stage": "input",
                                             "text": "test@example.org"}).is_success
    event = client.app.state.store.events()[0]
    assert set(event["policy_hits"]) == {"observe@1", "contact@1"}
    assert event["blocking_policies"] == ["contact@1"]


def test_cli_bundle_schema():
    load = runpy.run_path(str(ROOT / "scripts/policies.py"))["load"]
    assert load(json.dumps(BUNDLE).encode()).name == "Support"
    with pytest.raises(ValueError):
        load(b'{"name": "test", "name": "other"}')


def test_yaml_example_and_ambiguity():
    pytest.importorskip("yaml")
    load = runpy.run_path(str(ROOT / "scripts/policies.py"))["load"]
    raw = (ROOT / "deploy/policies/support.yaml").read_bytes()
    assert load(raw).policies[0].instruction.action == "block"
    for prefix in (b"name: Duplicate\n", b"family: &key support\nname: *key\n"):
        with pytest.raises(ValueError):
            load(prefix + raw)
