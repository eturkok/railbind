PYTHON ?= python3
PY := .venv/bin/python
PORT ?= 8080
RUFF_VERSION := 0.17.7

.PHONY: help setup dev run check quality test-api test-web lint contracts package load load-sites doctor
help:
	@printf '%s\n' 'make setup     Install the locked Python and Node dependencies' \
	  'make dev       Watch API and UI on loopback' 'make run       Launch the packaged app' \
	  'make doctor    Check toolchain and dependencies' 'make contracts Refresh OpenAPI and rule metadata' \
	  'make check     Verify contracts, build both UIs, run all unit tests' \
	  'make lint      Run Ruff and TypeScript checks' 'make quality   Run 400 local decision cases' \
	  'make load      Run 15 minutes of local ASGI traffic' 'make load-sites Check two runtimes at 100 requests per second for 3 minutes' \
	  'make package   Build a validated release ZIP'

setup:
	$(PYTHON) -m venv .venv
	$(PY) -m pip install -r backend/dev.lock
	npm --prefix web ci --no-audit --no-fund
	$(PY) scripts/doctor.py

doctor:
	$(PYTHON) scripts/doctor.py

dev:
	$(PY) scripts/dev.py --port $(PORT)

run:
	PORT=$(PORT) ./run.sh

contracts:
	$(PY) scripts/contracts.py

test-api:
	$(PY) -m pytest -q

test-web:
	cd web && npm run build && npm run demo && npm test

check:
	./scripts/check.sh

lint:
	$(PY) -m pip install "ruff==$(RUFF_VERSION)"
	$(PY) -m ruff check backend scripts
	npm --prefix web run check

quality:
	@mkdir -p reports
	$(PY) scripts/quality.py > reports/local-quality.json.tmp
	mv reports/local-quality.json.tmp reports/local-quality.json
	@cat reports/local-quality.json

load:
	@mkdir -p reports
	$(PY) scripts/load.py --rate 20 --seconds 900 > reports/local-load.json.tmp
	mv reports/local-load.json.tmp reports/local-load.json
	@cat reports/local-load.json

load-sites:
	@mkdir -p reports
	$(PY) scripts/load.py --rate 100 --seconds 180 --two-sites > reports/local-two-site.json.tmp
	mv reports/local-two-site.json.tmp reports/local-two-site.json
	@cat reports/local-two-site.json

package: check
	$(PY) scripts/package.py
