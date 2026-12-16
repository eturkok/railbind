"""Export, preview and apply a versioned guardrail through a management gateway."""
import argparse
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from railbind.bundles import signature
from railbind.contracts import Bundle, Promote
from railbind.tls import trust_store
from railbind.wire_json import decode


def load(raw):
    if len(raw) > 900_000:
        raise ValueError("too large")
    if raw.lstrip().startswith(b"{"):
        return Bundle.model_validate(decode(raw))
    import yaml

    class StrictLoader(yaml.SafeLoader):
        def compose_node(self, parent, index):
            if self.check_event(yaml.AliasEvent):
                raise ValueError("aliases disabled")
            return super().compose_node(parent, index)

        def construct_mapping(self, node, deep=False):
            keys = [self.construct_object(k) for k, _ in node.value]
            if not all(isinstance(k, str) for k in keys) or len(set(keys)) != len(keys):
                raise ValueError("ambiguous key")
            return super().construct_mapping(node, deep)

    try:
        return Bundle.model_validate(yaml.load(raw, Loader=StrictLoader))
    except yaml.YAMLError:
        raise ValueError("invalid YAML") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("validate", "export", "plan", "apply"))
    parser.add_argument("source", help="Bundle path, or guardrail@version for export")
    parser.add_argument("--gateway", help="HTTPS management origin")
    parser.add_argument("--target", action="append", default=[])
    parser.add_argument("--revision", type=int)
    parser.add_argument("--plan")
    args = parser.parse_args()
    if args.action != "export":
        bundle = load(Path(args.source).read_bytes())
        digest = signature(bundle)
        if args.action == "validate":
            print(digest)
            return
    url = urlsplit(args.gateway or "")
    if url.scheme != "https" or not url.hostname or url.username is not None or url.path or url.query or url.fragment:
        parser.error("Use an HTTPS gateway origin")
    token = os.getenv("PILOT_ADMIN_TOKEN")
    headers = {"Authorization": "Bearer " + token} if token else {}
    with httpx.Client(base_url=args.gateway, verify=trust_store(), headers=headers, trust_env=False,
                      follow_redirects=False, timeout=30) as client:
        if args.action == "export":
            if not re.fullmatch("[a-z][a-z0-9-]{1,47}@[1-9][0-9]{0,9}", args.source):
                parser.error("Expected guardrail@version")
            import yaml
            response = client.get("/api/bundles/" + args.source).raise_for_status()
            bundle = Bundle.model_validate(decode(response.content))
            print(yaml.safe_dump(bundle.model_dump(exclude_none=True), allow_unicode=True, sort_keys=False))
            return
        if args.action == "apply" and (not args.plan or not args.revision):
            parser.error("Apply requires the reviewed --revision and --plan from plan")
        revision = args.revision or decode(client.get("/api/state").raise_for_status().content)["catalog"]["revision"]
        command = Promote(kind="promote", bundle=bundle, revision=revision, targets=args.target).model_dump()
        plan = decode(client.post("/api/bundles/plan", json=command).raise_for_status().content)
        if plan["sha256"] != digest or plan["revision"] != revision:
            raise ValueError("plan mismatch")
        if args.action == "apply" and args.plan != plan["plan"]:
            parser.error("Reviewed plan differs from this environment, revision, bundle or route set")
        if args.action == "apply" and plan["changed"]:
            result = decode(client.post("/api/action", json=command).raise_for_status().content)
            plan["applied_revision"] = result["revision"]
        print(json.dumps(plan, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, TypeError, KeyError, RecursionError, OverflowError, httpx.HTTPError):
        raise SystemExit("Check the bundle, target pins, current revision and management gateway.") from None
