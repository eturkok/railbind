#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
.venv/bin/python -m pip --disable-pip-version-check --no-cache-dir check
.venv/bin/python scripts/contracts.py --check
(cd web && npm run build && npm run demo && npm test)
.venv/bin/python -m pytest -q
