"""Synthetic checks for an isolated, freshly seeded API in either deployment mode."""
import os
import httpx


def verify_runtime(client):
    assert client.get("/health").json()["status"] == "ok"
    for text, code in [("Merhaba", 200), ("Adresim test@example.org", 403), ("Çıktı testi", 403)]:
        res = client.post("/v1/chat/completions", json={"model":"staff-chat",
                          "messages":[{"role":"user","content":text}]})
        assert res.status_code == code, res.status_code
        if code == 403:
            assert set(res.json()) == {"error","trace_id"}
        else:
            assert res.json()["usage"]["total_tokens"] > 0
    res = client.post("/v1/evaluate", json={"target":"staff-chat","stage":"input","text":"a@example.org"})
    assert res.status_code == 200 and res.json()["decision"] == "block"
    tool_headers = {
        "MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "tools/list",
        "Accept": "application/json, text/event-stream",
    }
    message = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {},
    }}}
    reply = client.post("/v1/mcp/operations-tools", json=message, headers=tool_headers)
    assert {t["name"] for t in reply.raise_for_status().json()["result"]["tools"]} == {"search_documents", "get_status"}


if __name__ == "__main__":
    origin = os.getenv("RB_URL", "http://127.0.0.1:8080")
    with httpx.Client(base_url=origin, timeout=10, trust_env=False) as client:
        verify_runtime(client)
    print("Sabit örneklerin beklenen kararları doğrulandı.")
