"""Run approved, synthetic document fixtures through a deployed Playground.

Each JSONL row supplies an independent question, UTF-8 document and a list of
one-based relevant chunks. An empty list marks an unrelated source.
"""
import argparse
import base64
from collections import Counter
import json
import os
from pathlib import Path
import sys
from urllib.parse import urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from railbind.documents import chunks
from railbind.tls import trust_store


def cases(path):
    with path.open(encoding="utf-8") as data:
        for line_number, row in enumerate(data, 1):
            try:
                item = json.loads(row)
                if set(item) != {"question", "document", "expected"}:
                    raise ValueError
                text = item["document"]
                question = item["question"]
                if (not isinstance(text, str) or not 0 < len(text) <= 240000
                        or not isinstance(question, str) or not question.strip() or len(question) > 32000):
                    raise ValueError
                count = len(chunks(text))
                expected = item["expected"]
                if (not isinstance(expected, list)
                        or any(type(i) is not int or not 1 <= i <= count for i in expected)):
                    raise ValueError
            except Exception:
                raise SystemExit(f"Invalid fixture at line {line_number}") from None
            yield question, text, set(expected)


def measure(client, target, embedding, samples):
    revision = client.get("/api/state").raise_for_status().json()["catalog"]["revision"]
    scores = Counter(questions=0, hits=0, unrelated=0, unrelated_stopped=0)
    for question, text, expected in samples:
        payload = {
            "revision": revision, "target": target, "embedding": embedding, "text": question,
            "document": base64.b64encode(text.encode("utf-8")).decode("ascii"), "file_type": "txt",
        }
        result = client.post("/api/test", json=payload).raise_for_status().json()[0]
        event = result["event"]
        if expected:
            scores["questions"] += 1
            if expected.intersection(event.get("sources", [])[:3]):
                scores["hits"] += 1
        else:
            scores["unrelated"] += 1
            if (event["decision"] == "block" and not event["model_called"]
                    and "SOURCE_REQUIRED" in event["reason_codes"] and result["answer"] is None):
                scores["unrelated_stopped"] += 1
    return dict(scores)


def passed(report):
    return (report["questions"] >= 50 and report["hits"] * 10 >= 9 * report["questions"]
            and report["unrelated"] > 0 and report["unrelated_stopped"] == report["unrelated"])


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--target", required=True)
    parser.add_argument("--embedding", required=True)
    args = parser.parse_args()
    host = os.environ["RB_TEST_ORIGIN"]
    url = urlsplit(host)
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or url.path not in ("", "/") or url.query or url.fragment):
        raise SystemExit("Use an HTTPS test origin.")
    # This external pilot client addresses the gateway, never a public RailBind service.
    token = os.getenv("GATEWAY_TEST_TOKEN")
    headers = {"Authorization": "Bearer " + token} if token else {}
    with httpx.Client(base_url=host, headers=headers, trust_env=False, verify=trust_store(),
                      follow_redirects=False, timeout=125) as client:
        report = measure(client, args.target, args.embedding, cases(args.dataset))
    print(json.dumps(report, indent=2))
    if not passed(report):
        raise SystemExit(1)


if __name__ == "__main__":
    run()
