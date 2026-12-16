"""Check the local toolchain without making network calls or loading any secret."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    errors = []
    python = ROOT / ".venv/bin/python"
    tools = {"Python": [str(python), "--version"], "Node": ["node", "--version"], "npm": ["npm", "--version"]}
    for tool, command in tools.items():
        if not shutil.which(command[0]):
            errors.append(f"{tool} is missing. Install prerequisites and run make setup.")
            continue
        version = subprocess.check_output(command, text=True).strip()
        print(version if tool == "Python" else f"{tool} {version}")
        if tool == "Node" and version.lstrip("v").split(".")[0] != (ROOT / ".node-version").read_text().strip():
            errors.append("Use the Node major in .node-version.")
        if tool == "Python" and not version.startswith("Python " + (ROOT / ".python-version").read_text().strip() + "."):
            errors.append("Use the Python minor in .python-version.")
    if python.is_file():
        result = subprocess.run([python, "-m", "pip", "--disable-pip-version-check", "--no-cache-dir", "check"], cwd=ROOT)
        if result.returncode:
            errors.append("Python packages are inconsistent. Run make setup.")
    web = ROOT / "web"
    packages = json.loads((web / "package.json").read_text())
    for name, expected in (packages["dependencies"] | packages["devDependencies"]).items():
        manifest = web / "node_modules" / name / "package.json"
        if not manifest.is_file() or json.loads(manifest.read_text())["version"] != expected:
            errors.append(f"Expected {name}@{expected}. Run make setup.")
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("Toolchain ready. Run make dev or make check.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
