"""Regression tests at API boundaries that contributors commonly change."""
from itertools import product
import json
from pathlib import Path
from typing import get_args

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest

from railbind.api import create_app
from railbind.contracts import Rule
from railbind.rules import Code, MAX_RULES, RULES, Stage
from railbind.store import SEED


def test_rule_catalog_is_complete_and_bilingual():
    assert set(get_args(Code)) == set(RULES)
    assert MAX_RULES == len({(code, stage) for code, spec in RULES.items() for stage in spec.stages})
    for spec in RULES.values():
        assert spec.en.strip() and spec.tr.strip() and spec.stages
        assert set(spec.stages) <= set(get_args(Stage))
    for policy in json.loads(SEED)["policies"]:
        for rule in policy["rules"]:
            Rule.model_validate(rule)


@pytest.mark.parametrize("code,stage", list(product(RULES, get_args(Stage))))
def test_editor_and_api_accept_the_same_stages(code, stage):
    if stage in RULES[code].stages:
        assert Rule(code=code, stage=stage, action="block").stage == stage
    else:
        with pytest.raises(ValidationError):
            Rule(code=code, stage=stage, action="block")


def test_comparison_pairs_are_searchable_without_storing_content(tmp_path):
    with TestClient(create_app(tmp_path / "comparison.db")) as client:
        initial = client.get("/api/state").json()["catalog"]
        target = initial["targets"][0]
        candidate = {**target["active"], "policies": ["privacy@1"]}
        data = {"target": target["id"], "revision": 1, "text": "Output test", "candidate": candidate}
        first, second = client.post("/api/test", json=data).raise_for_status().json()
        assert [first["event"]["variant"], second["event"]["variant"]] == ["active", "candidate"]
        assert first["event"]["decision"] == "block" and first["answer"] is None
        assert second["event"]["decision"] == "allow"
        comparison = first["event"]["comparison_id"]
        assert second["event"]["comparison_id"] == comparison
        assert first["event"]["trace_id"] != second["event"]["trace_id"]
        state = client.get("/api/state").json()
        assert state["catalog"] == initial
        assert len([e for e in state["events"] if e["comparison_id"] == comparison]) == 2
        assert "Output test" not in json.dumps(state)
        assert second["answer"] not in json.dumps(state)
        del data["candidate"]
        event = client.post("/api/test", json=data).json()[0]["event"]
        assert event["variant"] == "active" and "comparison_id" not in event


def test_router_boundaries_behind_gateways(tmp_path):
    db = tmp_path / "routes.db"
    admin = create_app(db, "admin")
    runtime = create_app(db, "runtime")
    paths = set(admin.openapi()["paths"])
    assert "/api/action" in paths and all(not route.startswith("/v1/") for route in paths)
    assert set(runtime.openapi()["paths"]) == {"/health", "/live", "/v1/evaluate", "/v1/chat/completions", "/v1/documents/chat", "/v1/mcp/{target}"}
    with TestClient(admin) as client:
        for path in ("/api/metrics", "/api/state"):
            assert client.get(path).status_code == 200
    for service in (admin, runtime):
        assert "securitySchemes" not in service.openapi()["components"]
        assert "/api/review" not in service.openapi()["paths"]


def test_release_versions_match(tmp_path):
    root = Path(__file__).resolve().parents[2]
    version = create_app(tmp_path / "version.db").version
    assert version == json.loads((root / "web/package.json").read_text())["version"]
    assert version == json.loads((root / "web/package-lock.json").read_text())["version"]
    assert f'appVersion: "{version}"' in (root / "deploy/railbind/Chart.yaml").read_text()
    for name in ("compose.yaml", "compose.files.yaml"):
        assert f"image: railbind:{version}" in (root / name).read_text()
