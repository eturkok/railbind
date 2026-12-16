"""Checks the disposable Compose stack. The scope is limited to loopback."""
import httpx


def verify_split(admin, runtime):
    state = admin.get("/api/state").raise_for_status().json()
    assert not {"review", "roles", "actor"} & state["session"].keys()
    status = admin.get("/api/audit/status").raise_for_status().json()
    assert status["pending"] >= 4 and not status["unresolved"]
    event = state["events"][0]
    response = admin.post("/api/audit/lookup", json={"identifier": event["trace_id"]})
    matches = response.raise_for_status().json()["matches"]
    assert any(m["record"].get("decision") == event["decision"] for m in matches)
    assert runtime.get("/api/audit/status").status_code == 404
    metrics = admin.get("/api/metrics").raise_for_status().json()
    assert metrics["stats"]["total"] >= 4 and metrics["stats"]["blocked"] >= 3
    assert metrics["stats"]["total"] == sum(p["total"] for p in metrics["points"])
    assert admin.post("/v1/evaluate", json={}).status_code == 404
    assert admin.post("/api/review", json={}).status_code == 404
    assert runtime.get("/api/state").status_code == 404


if __name__ == "__main__":
    with (
        httpx.Client(base_url="http://127.0.0.1:8080", trust_env=False, timeout=10) as admin,
        httpx.Client(base_url="http://127.0.0.1:8081", trust_env=False, timeout=10) as runtime,
    ):
        verify_split(admin, runtime)
    print("Split services verified")
