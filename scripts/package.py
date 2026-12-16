"""Package a fresh bundle, source, checks and optional validated local evidence."""
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZIP_DEFLATED

from release import verify_bundle, verify_version
from load import source_hash

base = Path(__file__).resolve().parents[1]
version, _ = verify_version(base, None)
files = {
    ".github/release-version", ".github/workflows/release.yaml",
    ".editorconfig", ".node-version", ".python-version", "Makefile", "pyproject.toml",
    "deploy/postgres/relay.sql", "docs/AUDIT.md", "docs/AUDIT.tr.md", "docs/BENCHMARKS.md", "docs/ROLLOUT.md", "docs/MULTI_DC.md", "LICENSE", "NOTICE", "CHANGELOG.md", "docs/RELEASING.md",
    "CONTRIBUTING.md", "docs/LOCAL.md", "docs/CONSOLE.md", "docs/PILOT.md",
    ".github/workflows/candidate.yaml", "deploy/postgres/grants.sql", "deploy/postgres/audit-reader.sql", "deploy/pilot/values.example.yaml", "deploy/pilot/checks.example.json", "docs/openapi.json", "docs/DEVELOPMENT.tr.md", "docs/POLICIES.tr.md", "docs/MCP.tr.md", "docs/GATEWAY.tr.md", "docs/ARCHITECTURE.md",
    ".github/workflows/compatibility.yaml", ".github/dependabot.yml", ".github/pull_request_template.md",
    ".gitignore", ".dockerignore", ".github/workflows/verify.yaml", "Dockerfile",
    "compose.yaml", "compose.files.yaml", "run.sh", "RailBind.command", "README.md",
    "README.tr.md", "docs/OPERATIONS.md", "THIRD_PARTY_NOTICES.txt",
    "backend/requirements.lock", "backend/dev.lock", "backend/railbind/seed.json",
    "web/package.json", "web/package-lock.json", "web/tsconfig.json", "web/build.mjs",
    "web/dist/index.html", "web/dist/assets/licenses.txt", "web/demo.mjs", "dist/RailBind_Demo.html"
}
for pattern in ("docs/assets/*.svg", "deploy/monitoring/*.yaml", "deploy/policies/*.yaml", "deploy/monitoring/*.json", "deploy/multi-dc/*.yaml", "backend/railbind/*.py", "backend/tests/*.py", "deploy/railbind/**/*.yaml",
                "web/src/**/*.tsx", "web/src/**/*.ts", "web/src/**/*.css", "web/tests/*.test.mjs",
                "scripts/*.py", "scripts/*.mjs", "scripts/*.sh", "scripts/*.cjs"):
    files.update(str(p.relative_to(base)) for p in base.glob(pattern))

html = (base / "web/dist/index.html").read_text()
bundles = re.findall(r'/assets/((?:client|preferences|style)-[A-Z0-9]+\.(?:css|js))"', html)
if len(set(bundles)) != 3:
    raise SystemExit("Build the web console before packaging")
files.update("web/dist/assets/" + name for name in bundles)
for name in ("local-load", "local-two-site", "local-quality"):
    path = base / "reports" / (name + ".json")
    if path.exists():
        data = json.loads(path.read_text())
        if not data or not isinstance(data, dict):
            raise SystemExit(f"Invalid report {name}")
        if name != "local-quality" and (
                data.get("version") != version or data.get("backend_sha256") != source_hash()
                or data.get("requests") != data.get("audited") or data.get("requests") != data.get("journaled")
                or data.get("unexpected_responses") != 0):
            continue
        files.add(str(path.relative_to(base)))

output = base / "dist"
output.mkdir(exist_ok=True)
archive = output / f"RailBind_v{version}.zip"
temp = archive.with_suffix(".zip.part")
with ZipFile(temp, "w", compression=ZIP_DEFLATED, compresslevel=9) as package:
    for path in sorted(files):
        source = base / path
        if not source.is_file() or source.resolve() != source:
            raise SystemExit(f"Unexpected source {path}")
        package.write(source, "railbind/" + path)
with ZipFile(temp) as package:
    assert package.testzip() is None
    assert set(package.namelist()) == {"railbind/" + f for f in files}
    for name in ("run.sh", "RailBind.command", "scripts/check.sh"):
        assert (package.getinfo("railbind/" + name).external_attr >> 16) & 0o111
verify_bundle(base, temp)
temp.replace(archive)
print(archive, len(files), "files", sha256(archive.read_bytes()).hexdigest())
