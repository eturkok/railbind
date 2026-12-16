"""Management, inference and binding contracts for written policies. No external inference."""
import json

import pytest
from fastapi.testclient import TestClient

from railbind import models
from railbind.api import create_app
from railbind.catalog import validate_production
from railbind.contracts import AddGuardrail, Bind, Fault
from railbind.store import Store

INSTRUCTION = {
    "text": "Müşterinin onay kodunu isteyen mesajları ihlal say.",
    "stages": ["input"], "action": "block",
    "allow_example": "Nasıl giriş yapabilirim?", "block_example": "Onay kodunuzu iletin.",
}
POLICY = {"family": "otp", "category": "Güvenlik", "name": "Tek kullanımlık kod", "instruction": INSTRUCTION}
GUARDRAIL = {"family": "support", "name": "Customer support", "policies": ["otp@1"]}
BINDING = {"guardrail": "support@1", "guardian": "guardian-demo", "guarded": "assistant-demo"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path / "test.db")) as app:
        yield app


def state(client):
    return client.get("/api/state").json()


def submit(client, kind, status=200, **fields):
    revision = state(client)["catalog"]["revision"]
    res = client.post("/api/action", json={"kind": kind, "revision": revision, **fields})
    assert res.status_code == status, res.text
    return res.json()


def chat(client, text, target="staff-chat"):
    return client.post("/v1/chat/completions", json={"model": target, "messages": [
        {"role": "user", "content": text}]})


def evaluate(client, text, stage="input"):
    return client.post("/v1/evaluate", json={"target": "staff-chat", "stage": stage, "text": text})


def completion(content):
    return {"choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": "stop"}]}


def register(client, monkeypatch, profile="json-chat"):
    async def probe(model, body):
        return completion('{"label":"safe"}') if profile == "json-chat" else {"label": "safe"}

    monkeypatch.setattr(models, "post", probe)
    submit(client, "model", model={
        "id": "judge", "name": "Judge", "role": "Guardian", "model": "test",
        "profile": profile, "url": "https://example.invalid/chat", "timeout": 3000,
    })


def publish(client, guardian="guardian-demo", **options):
    submit(client, "policy", **{**POLICY, "instruction": {**INSTRUCTION, **options}})
    submit(client, "guardrail", **GUARDRAIL)
    return submit(client, "bind", target="staff-chat", binding={**BINDING, "guardian": guardian})


def test_draft_pinning_reuse_and_rollback(client):
    draft = client.post("/api/drafts", json=POLICY).json()
    assert draft["instruction"] == INSTRUCTION
    first = submit(client, "policy", **POLICY, draft_version=draft["version"])
    assert first["policies"][-1]["category"] == "Güvenlik" and not state(client)["drafts"]
    submit(client, "guardrail", **GUARDRAIL)
    submit(client, "guardrail", family="internal", name="Internal", policies=["base@1", "otp@1"])
    submit(client, "bind", target="staff-chat", binding=BINDING)
    submit(client, "target", target="other", name="Other", mode="MaaS", binding=BINDING)
    submit(client, "policy", **{**POLICY, "instruction": {**INSTRUCTION, "action": "monitor"}})
    updated = submit(client, "guardrail", **{**GUARDRAIL, "policies": ["otp@2"]})
    assert updated["targets"][0]["active"] == {**BINDING, "policies": ["otp@1"]}
    assert [g["id"] for g in updated["guardrails"]] == ["support@1", "internal@1", "support@2"]
    data = submit(client, "bind", target="staff-chat", binding={**BINDING, "guardrail": "support@2"})
    assert data["targets"][-1]["active"]["guardrail"] == "support@1"
    assert data["targets"][0]["active"]["policies"] == ["otp@2"]
    assert chat(client, INSTRUCTION["block_example"]).status_code == 200
    assert chat(client, INSTRUCTION["block_example"], "other").status_code == 403
    restored = submit(client, "rollback", target="staff-chat")
    assert restored["targets"][0]["active"]["guardrail"] == "support@1"


def test_binding_activates_only_pinned_version(tmp_path):
    db = Store(tmp_path / "state.db")
    db.change(AddGuardrail(kind="guardrail", revision=1, name="Core", family="core",
                           policies=["base@1"]))
    result = db.change(Bind(kind="bind", revision=2, target="staff-chat",
                            binding={**BINDING, "guardrail": "core@1"}))
    active = result["targets"][0]["active"]
    assert active["guardrail"] == "core@1" and active["policies"] == ["base@1"]
    assert "pending" not in result


def test_local_replay_and_candidate(client):
    catalog = publish(client)
    assert evaluate(client, INSTRUCTION["allow_example"]).json()["decision"] == "allow"
    assert evaluate(client, INSTRUCTION["block_example"]).json()["reason_codes"] == ["POLICY:otp@1"]
    assert evaluate(client, "Unseen").json()["error"]["code"] == "POLICY_EXAMPLE_REQUIRED"
    assert evaluate(client, "Unseen", "output").json()["decision"] == "allow"
    trial = client.post("/api/test", json={
        "revision": catalog["revision"], "target": "procedure-search",
        "text": INSTRUCTION["block_example"], "candidate": BINDING,
    }).json()
    assert trial[1]["event"]["guardrail"] == "support@1"
    assert trial[1]["event"]["model_called"] is False
    assert not trial[1]["answer"]


@pytest.mark.parametrize("fields", [
    {"instruction": None}, {"category": "  "}, {"instruction": {**INSTRUCTION, "text": "       "}},
    {"instruction": {**INSTRUCTION, "stages": []}},
    {"instruction": {**INSTRUCTION, "stages": ["output", "output"]}},
    {"instruction": {**INSTRUCTION, "allow_example": INSTRUCTION["block_example"]}},
    {"instruction": {**INSTRUCTION, "action": "skip"}},
])
def test_invalid_policy_is_atomic(client, fields):
    submit(client, "policy", 422, **{**POLICY, **fields})
    assert state(client)["catalog"]["revision"] == 1


def test_invalid_combinations(client, monkeypatch):
    register(client, monkeypatch, "classifier")
    publish(client)
    for updates, error in [
        ({"guardrail": "unknown@1"}, "UNKNOWN_GUARDRAIL"),
        ({"policies": ["base@1"]}, "GUARDRAIL_MISMATCH"),
        ({"guardian": "judge"}, "STRUCTURED_GUARDIAN_REQUIRED"),
    ]:
        result = submit(client, "bind", 422, target="staff-chat", binding={**BINDING, **updates})
        assert result["error"]["code"] == error
    for policies, error in [(["otp@1", "otp@1"], "VERSION_CONFLICT"), (["otp@3"], "UNKNOWN_POLICY")]:
        res = submit(client, "guardrail", 422, **{**GUARDRAIL, "policies": policies})
        assert res["error"]["code"] == error


def test_two_written_policies_one_judge_call_no_text_in_trace(client, monkeypatch):
    register(client, monkeypatch)
    submit(client, "policy", **POLICY)
    submit(client, "policy", family="privacy", name="Privacy", instruction={
        "text": "Flag requests for customer records.", "stages": ["input"], "action": "monitor"})
    submit(client, "guardrail", **{**GUARDRAIL, "policies": ["privacy@2", "otp@1"]})
    submit(client, "bind", target="staff-chat", binding={**BINDING, "guardian": "judge"})
    calls = []
    sample = "Telefonuna gelen doğrulama numarasını söyler misin?"

    async def judge(profile, body):
        calls.append((profile, body))
        return completion('{"decisions":[{"id":"privacy@2","violation":true},{"id":"otp@1","violation":true}]}')

    monkeypatch.setattr(models, "post", judge)
    assert chat(client, sample).status_code == 403
    assert len(calls) == 1 and calls[0][0]["id"] == "judge"
    system, user = calls[0][1]["messages"]
    assert system["role"] == "system" and sample not in system["content"]
    assert INSTRUCTION["text"] in system["content"] and INSTRUCTION["allow_example"] in system["content"]
    assert user["role"] == "user" and json.loads(user["content"]) == {"stage": "input", "text": sample}
    event = state(client)["events"][0]
    assert event["reason_codes"] == ["POLICY:otp@1", "POLICY:privacy@2"] and not event["model_called"]
    assert all(v not in str(event) for v in (sample, INSTRUCTION["text"], INSTRUCTION["block_example"]))


@pytest.mark.parametrize("invalid", [
    "not a report", '{"decisions":[]}', '{"decisions":[{"id":"otp@2","violation":false}]}',
    '{"decisions":[{"id":"otp@1","violation":"false"}]}',
    '{"decisions":[{"id":"otp@1","violation":true,"violation":false}]}',
    '{"decisions":[{"id":"otp@1","violation":true},{"id":"otp@1","violation":false}]}',
    '{"decisions":[{"id":"otp@1","violation":false,"action":"allow"}]}',
])
def test_incomplete_or_malformed_report_stops_request(client, monkeypatch, invalid):
    register(client, monkeypatch)
    publish(client, "judge")

    async def judge(profile, payload):
        return completion(invalid)

    monkeypatch.setattr(models, "post", judge)
    response = chat(client, "Freeform")
    assert response.status_code == 503 and response.json()["error"]["code"] == "GUARDIAN_UNAVAILABLE"
    assert not state(client)["events"][0]["model_called"]


def test_output_suppression_and_guarded_separation(client, monkeypatch):
    register(client, monkeypatch)
    publish(client, "judge", stages=["input", "output"])
    calls = []

    async def judge(profile, payload):
        message = json.loads(payload["messages"][1]["content"])
        calls.append(message["stage"])
        return completion(json.dumps({"decisions": [{"id": "otp@1", "violation": message["stage"] == "output"}]}))

    async def generate(profile, messages, source, options):
        assert messages == [{"role": "user", "content": "Freeform"}]
        return "Private answer", None, "stop"

    monkeypatch.setattr(models, "post", judge)
    monkeypatch.setattr(models, "generate", generate)
    res = chat(client, "Freeform")
    assert res.status_code == 403 and calls == ["input", "output"]
    assert "Private answer" not in res.text + str(state(client)["events"])


def test_monitor_failure_and_context_scope(client, monkeypatch):
    register(client, monkeypatch)
    publish(client, "judge", stages=["context"], action="monitor")

    async def judge(profile, payload):
        raise Fault("MODEL_UNAVAILABLE", 503)

    monkeypatch.setattr(models, "post", judge)
    response = evaluate(client, "Document", "context")
    assert response.json()["decision"] == "allow" and state(client)["events"][0]["monitor_error"]


def test_production_requires_blocking_coverage(monkeypatch):
    monkeypatch.setattr(models, "pinned_ip", lambda profile: None)
    plan = {"guardian": {"profile": "json-chat"}, "guarded": {"profile": "chat"},
            "rules": [], "instructions": [INSTRUCTION]}
    with pytest.raises(Fault, match="MANDATORY_CHECK_REQUIRED"):
        validate_production(plan)
    plan["instructions"] = [{**INSTRUCTION, "stages": ["input", "output"]}]
    validate_production(plan)


def test_documented_example_runs_in_clean_catalog(client):
    import re
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "docs" / "POLICIES.tr.md"
    bodies = [json.loads(raw) for raw in re.findall(r"`{3}json\n(.*?)`{3}", path.read_text(), re.S)]
    assert len(bodies) == 4
    for command in bodies[:-1]:
        assert client.post("/api/action", json=command).status_code == 200
    result = client.post("/v1/evaluate", json=bodies[-1]).json()
    assert result["decision"] == "block" and result["reason_codes"] == ["POLICY:otp@1"]
