"""Compare internal readiness responses before admitting sites to a shared traffic pool."""
import argparse
import asyncio
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from railbind.tls import trust_store
from railbind.wire_json import decode


def compare(sites, minimum):
    if len(sites) < 2 or minimum < 1:
        raise ValueError("Supply at least two sites and a positive revision")
    snapshots = set()
    for name, state in sites.items():
        if not isinstance(state, dict):
            raise ValueError("Unexpected readiness response")
        revision, digest, version = (state.get(key) for key in ("revision", "catalog_sha256", "version"))
        if (state.get("status") != "ok" or state.get("mode") != "runtime" or state.get("site") != name
                or type(revision) is not int or revision < minimum or not isinstance(digest, str)
                or not re.fullmatch("[0-9a-f]{64}", digest) or not isinstance(version, str)
                or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version)):
            raise ValueError("Unexpected site, mode, version or catalog")
        snapshots.add((revision, digest, version))
    if len(snapshots) != 1:
        raise ValueError("Sites disagree on release, revision or catalog digest")
    revision, digest, version = snapshots.pop()
    return {"sites": sorted(sites), "revision": revision, "catalog_sha256": digest, "version": version}


async def probe(specs, minimum):
    origins = {}
    for spec in specs:
        name, _, url = spec.partition("=")
        parsed = urlsplit(url)
        if (not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,62}", name) or name in origins
                or parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
                or parsed.path not in ("", "/") or parsed.query or parsed.fragment or parsed.port == 0):
            raise ValueError("Expected unique site IDs and HTTPS monitoring origins")
        origins[name] = url.rstrip("/")
    async with httpx.AsyncClient(verify=trust_store(), trust_env=False, timeout=10, follow_redirects=False) as client:
        replies = await asyncio.gather(*(client.get(origin + "/health") for origin in origins.values()))
    return compare({name: decode(reply.raise_for_status().content)
                    for name, reply in zip(origins, replies, strict=True)}, minimum)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--helm", action="store_true", help="Emit a Helm pin for a verified checkpoint")
    parser.add_argument("--min-revision", type=int, required=True)
    parser.add_argument("sites", nargs="+", metavar="SITE=HTTPS_ORIGIN")
    args = parser.parse_args()
    try:
        result = asyncio.run(probe(args.sites, args.min_revision))
        if args.helm:
            result = {"multiDC": {"minCatalogRevision": result["revision"], "minCatalogSha256": result["catalog_sha256"]}}
        print(json.dumps(result, indent=2))
    except (httpx.HTTPError, ValueError, OSError, RecursionError):
        raise SystemExit("Site check failed. Verify TLS, readiness, site identity, version and catalog.") from None
