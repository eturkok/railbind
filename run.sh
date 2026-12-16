#!/bin/sh
set -eu
cd "$(dirname "$0")"
umask 077
if [ ! -x .venv/bin/python ]; then
  "${PYTHON:-python3}" -m venv .venv
fi
if ! .venv/bin/python - <<'PY'
import importlib.metadata as metadata
import sys
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("Python 3.11+ is required. Use Python 3.14 for the tested setup.")
for line in Path("backend/requirements.lock").read_text().splitlines():
    name, version = line.split("==")
    try:
        if metadata.version(name) != version:
            sys.exit(1)
    except metadata.PackageNotFoundError:
        sys.exit(1)
PY
then
  .venv/bin/python -m pip install -r backend/requirements.lock
fi
if [ ! -f web/dist/index.html ] || [ ! -d web/dist/assets ]; then
  (cd web && npm ci && npm run build)
fi
exec .venv/bin/python -m uvicorn railbind.main:app --app-dir backend --host 127.0.0.1 --port "${PORT:-8080}" --no-proxy-headers --no-access-log
