"""Check the version and contents of a RailBind distribution before publishing."""

import argparse
import json
from pathlib import Path
import re
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
SEMVER = r"(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)"


def verify_version(root: Path, tag: str | None) -> tuple[str, str]:
    def read(name: str) -> str:
        return (root / name).read_text(encoding="utf-8")

    package = json.loads(read("web/package.json"))
    version = package["version"]
    if not re.fullmatch(SEMVER, version) or (tag is not None and tag != f"v{version}"):
        raise ValueError(f"Expected a stable v{version} release, received {tag!r}")
    lock = json.loads(read("web/package-lock.json"))
    if version != lock["version"] or version != lock["packages"][""]["version"]:
        raise ValueError("Refresh the console lockfile")
    if any(item.get("license") != "Apache-2.0" for item in (package, lock["packages"][""])):
        raise ValueError("Missing Apache-2.0 metadata")
    if json.loads(read("docs/openapi.json"))["info"]["version"] != version:
        raise ValueError("Refresh the API contract")
    for name, marker in (
        ("deploy/railbind/Chart.yaml", f"version: {version}\n"),
        ("deploy/railbind/Chart.yaml", f'appVersion: "{version}"\n'),
        ("Dockerfile", f'org.opencontainers.image.version="{version}"'),
        ("compose.yaml", f"image: railbind:{version}\n"),
        ("web/src/main.tsx", f"RailBind {version} "),
        ("web/demo.mjs", f"<title>RailBind {version} "),
        ("backend/railbind/mcp_client.py", f'"version": "{version}"'),
    ):
        if marker not in read(name):
            raise ValueError(f"{name} does not match {version}")
    entries = re.split(r"(?m)^## ", read("CHANGELOG.md"))
    if len(entries) < 2 or not entries[1].startswith(f"{version} — "):
        raise ValueError(f"The first changelog entry must document {version}")
    notes = entries[1].partition("\n")[2].strip()
    if not notes:
        raise ValueError("Empty release notes")
    return version, notes


def verify_bundle(root: Path, archive: Path) -> None:
    with ZipFile(archive) as bundle:
        if bundle.testzip() is not None:
            raise ValueError("Corrupt release archive")
        for name in ("LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.txt", "CHANGELOG.md"):
            if bundle.read("railbind/" + name) != (root / name).read_bytes():
                raise ValueError(f"Stale {name} in release archive")
        for name in ("docs/ROLLOUT.md", "scripts/policies.py", "deploy/policies/support.yaml",
                     "deploy/monitoring/dashboard.json", "deploy/monitoring/alerts.yaml",
                     "scripts/archive_audit.py", "deploy/postgres/audit-reader.sql", "docs/MULTI_DC.md", "scripts/check_sites.py", "deploy/multi-dc/common.yaml",
                     "deploy/multi-dc/dc-a.yaml", "deploy/multi-dc/dc-b.yaml"):
            if bundle.read("railbind/" + name) != (root / name).read_bytes():
                raise ValueError(f"Stale multi-DC file {name}")
        demo = bundle.read("railbind/dist/RailBind_Demo.html")
        notices = bundle.read("railbind/web/dist/assets/licenses.txt")
        for marker in (b"Apache License", b"RailBind contributors", b"--- react ---"):
            if marker not in demo or marker not in notices:
                raise ValueError(f"Missing license notice {marker!r}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="Require the exact tag vX.Y.Z")
    parser.add_argument("--archive", type=Path, help="Check a finished application ZIP")
    parser.add_argument("--notes", type=Path, help="Write the release notes as Markdown")
    args = parser.parse_args()
    version, notes = verify_version(ROOT, args.tag)
    if args.archive:
        if args.archive.name != f"RailBind_v{version}.zip":
            raise ValueError("Archive name does not match the version")
        verify_bundle(ROOT, args.archive)
    if args.notes:
        args.notes.write_text(notes + "\n", encoding="utf-8")
    print(version)


if __name__ == "__main__":
    main()
