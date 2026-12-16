"""External acceptance client. It never publishes, changes a binding or executes an MCP tool."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from uuid import UUID

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from railbind.mcp_client import MODERN, PREFIX
from railbind.tls import trust_store
from railbind.wire_json import decode

SERVICES = ("admin", "ai", "mcp")


def normalize(config):
    if "maas" in config and "ai" not in config:
        config = dict(config)
        config["ai"] = config.pop("maas")
    return config


class GateFailure(Exception):
    pass


def require(condition, message):
    if not condition:
        raise GateFailure(message)


def validate(config):
    config = normalize(config)
    expected = {*SERVICES, "chat_target", "mcp_target", "guardrail", "tool", "visible_tools", "tenant"}
    require(set(config) == expected, "Check HTTPS pilot configuration fields")
    for key in SERVICES:
        url = urlsplit(config[key])
        require(url.scheme == "https" and url.hostname and url.username is None and not url.path
                and not url.query and not url.fragment and url.port != 0, "Use HTTPS origins only")
    for key in ("chat_target", "mcp_target"):
        require(re.fullmatch(r"[a-z][a-z0-9-]{1,47}", config[key]), "Invalid route")
    require(isinstance(config["visible_tools"], list) and config["tool"] in config["visible_tools"],
            "The test tool must be visible")


def run(config, clients):
    """Validate deployment contracts. Emit checks and correlation IDs without bodies or auth material."""
    config, clients = normalize(config), normalize(clients)
    validate(config)
    receipts = []

    def send(service, path, payload=None, status=200, headers=None):
        response = clients[service].request("GET" if payload is None else "POST", path,
                                            json=payload, headers=headers)
        require(response.status_code == status, f"{service} {path} returned {response.status_code}")
        try:
            correlation = UUID(response.headers["X-Request-ID"]).hex
        except (ValueError, KeyError):
            raise GateFailure(f"{service} missing gateway correlation") from None
        receipts.append({"path": path, "status": status, "request_id":correlation})
        return decode(response.content)

    state = send("admin", "/api/state")
    require(state["session"]["production"] is True and state["session"]["tenant"] == config["tenant"],
            "Unexpected installation")
    catalog = state["catalog"]
    revision = catalog["revision"]
    routes = {item["id"]:item for item in catalog["targets"]}
    chat = config["chat_target"]
    mcp = config["mcp_target"]
    require(routes[chat]["mode"] in ("Proxy","AI Gateway","MaaS") and routes[mcp]["mode"] == "MCP", "Wrong route types")
    for key in (chat,mcp):
        require(routes[key]["active"].get("guardrail") == config["guardrail"], "Unexpected active guardrail")
    test_text = "Synthetic test test@example.org"
    evaluation = send("ai", "/v1/evaluate", {"target":chat, "stage":"input", "text":test_text})
    require(evaluation["decision"] == "block" and "EMAIL_FOUND" in evaluation["reason_codes"],
            "Email policy did not block")
    blocked = send("ai", "/v1/chat/completions", {
        "model":chat, "messages":[{"role":"user","content":test_text}]}, 403)
    require(blocked["error"]["code"] == "POLICY_BLOCKED" and "choices" not in blocked,
            "Expected a content block, not a gateway access error")
    allowed = send("ai", "/v1/chat/completions", {
        "model":chat, "messages":[{"role":"user","content":"Answer with the single word OK."}],
        "max_tokens":64})
    require(allowed["choices"][0]["message"]["content"].strip(), "Missing synthetic response")
    tools = send("mcp", "/v1/mcp/" + mcp, {
        "jsonrpc":"2.0","method":"tools/list","id":1,
        "params":{"_meta":{PREFIX+"protocolVersion":MODERN,PREFIX+"clientCapabilities":{}}},
    }, headers={"Mcp-Method":"tools/list", "MCP-Protocol-Version":MODERN,
                "Accept":"application/json, text/event-stream"})
    names = [item["name"] for item in tools["result"]["tools"]]
    require(sorted(names) == sorted(config["visible_tools"]), "Gateway discovery visibility differs")
    rehearsal = send("admin", "/api/test", {"revision":revision,"target":mcp,"tool":config["tool"],
                    "text":"{}", "sample_result":"[SECRET] synthetic example"})[0]
    event = rehearsal["event"]
    expected_guardrail = routes[mcp]["active"]["tool_guardrails"].get(config["tool"], config["guardrail"])
    require(event["guardrail"] == expected_guardrail and event["simulation"] and not event["tool_called"]
            and event["decision"] == "block" and event["steps"][-1]["stage"] == "output"
            and rehearsal["answer"] is None, "MCP simulated output failed")
    last = send("admin", "/api/state")
    require(last["catalog"]["revision"] == revision, "Catalog changed during pilot")
    events = {item["trace_id"]: item for item in last["events"]}
    for trace, index in ((evaluation["trace_id"],1),(blocked["trace_id"],2),(event["trace_id"],5)):
        require(trace in events and events[trace]["request_id"] == receipts[index]["request_id"]
                and events[trace]["revision"] == revision, "Decision record mismatch")
    require(not events[blocked["trace_id"]]["model_called"], "An input block reached the model")
    return {"checked_at":datetime.now(timezone.utc).isoformat(), "catalog_revision": revision,
            "scope":"gateway smoke only", "requests":receipts, "tool_execution":False}


def main():
    from contextlib import ExitStack

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    args = parser.parse_args()
    try:
        raw_config = decode(args.config.read_text())
        config = normalize(raw_config)
        validate(config)
        with ExitStack() as stack:
            clients = {}
            for service in SERVICES:
                hostname = urlsplit(config[service]).hostname
                require(hostname != "example.org" and not hostname.endswith(".example.org"),
                        "Configure actual pilot gateway origins first")
                token = os.getenv("PILOT_" + service.upper() + "_TOKEN")
                if service == "ai" and not token and "maas" in raw_config:
                    token = os.getenv("PILOT_MAAS_TOKEN")
                headers = {"Authorization":"Bearer " + token} if token else {}
                clients[service] = stack.enter_context(httpx.Client(
                    base_url=config[service], headers=headers, verify=trust_store(),
                    timeout=125, follow_redirects=False, trust_env=False))
            print(json.dumps(run(config,clients),indent=2))
    except GateFailure as exc:
        raise SystemExit(str(exc)) from None
    except (KeyError, ValueError, TypeError, IndexError, OSError, httpx.HTTPError):
        raise SystemExit("Pilot failed. Inspect gateway, configuration and upstream health.") from None


if __name__ == "__main__":
    main()
