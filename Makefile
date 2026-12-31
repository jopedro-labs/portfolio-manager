SHELL := /bin/bash
.SHELLFLAGS := -eu -o pipefail -c

VENV := .venv
PYTHON := $(VENV)/bin/python3
PIP := $(PYTHON) -m pip
RUFF := $(VENV)/bin/ruff
MYPY := $(VENV)/bin/mypy
PYTEST := $(VENV)/bin/pytest
BANDIT := $(PYTHON) -m bandit
SENTINEL := $(VENV)/bin/the-sentinel
export PYTHONPATH := $(CURDIR)

.PHONY: help venv install format lint typecheck security test check \
	audit audit-with-report \
	migrate snapshot analysis analysis-refresh dashboard projections \
	quality quality-refresh gdrive-push gdrive-pull push-reports report report-html report-md \
	clean clean-venv

help:
	@echo "portfolio-manager -- Available commands:"
	@echo "  make venv             - Create virtual environment (.venv)"
	@echo "  make install          - Install package in editable mode with [dev] extras and local libs"
	@echo "  make format           - Auto-fix lint issues and format code with ruff"
	@echo "  make lint             - Run ruff lint and format checks"
	@echo "  make typecheck        - Run mypy static type checks"
	@echo "  make security         - Run bandit and pip-audit security scans"
	@echo "  make test             - Run pytest test suite"
	@echo "  make check            - Run lint, typecheck, and test"
	@echo "  make audit            - Run the-sentinel in audit mode against current repo"
	@echo "  make audit-with-report - Run audit and write JSON + Markdown reports"
	@echo "  make migrate          - Reconcile portfolio seed JSON into SQLite database"
	@echo "  make snapshot         - Pull DB, JSONs & screenshot from GDrive, save snapshot & push DB"
	@echo "  make analysis         - Run portfolio and asset performance analysis (cached fundamentals)"
	@echo "  make analysis-refresh - Run portfolio analysis forcing live API fetch (bypassing cache)"
	@echo "  make dashboard        - Compute dashboard overview metrics and time-series aggregates"
	@echo "  make projections      - Run compound growth and wealth accumulation simulations"
	@echo "  make quality          - Evaluate fundamental quality tiers for stocks and ETFs (cached)"
	@echo "  make quality-refresh  - Evaluate fundamental quality tiers forcing live API fetch"
	@echo "  make gdrive-push      - Push/upload local database, JSON configs, and reports to Google Drive"
	@echo "  make gdrive-pull      - Pull/download database and JSON configs from Google Drive"
	@echo "  make push-reports     - Upload generated Markdown reports to Google Drive (overwriting existing)"
	@echo "  make report           - Generate daily report as Markdown saved to reports/"
	@echo "  make report-html      - Generate report as HTML saved to reports/"
	@echo "  make report-md        - Generate report as Markdown saved to reports/ (alias)"
	@echo "  make clean            - Remove generated files, caches, and build artifacts"
	@echo "  make clean-venv       - Remove .venv directory"

$(VENV)/bin/activate:
	python3 -m venv $(VENV)
	$(PIP) install --upgrade pip setuptools wheel

venv: $(VENV)/bin/activate

install: venv
	$(PIP) install --upgrade pip setuptools wheel
	@if [ -d "core-services" ]; then \
		$(PIP) install --no-build-isolation -e "./core-services[gdrive]"; \
	elif [ -d "../core-services" ]; then \
		$(PIP) install --no-build-isolation -e "../core-services[gdrive]"; \
	fi
	@if [ -d "finances-services" ]; then \
		$(PIP) install --no-build-isolation -e "./finances-services"; \
	elif [ -d "../finances-services" ]; then \
		$(PIP) install --no-build-isolation -e "../finances-services"; \
	fi
	@if [ -d "the-sentinel" ]; then \
		$(PIP) install --no-build-isolation -e "./the-sentinel"; \
	elif [ -d "../the-sentinel" ]; then \
		$(PIP) install --no-build-isolation -e "../the-sentinel"; \
	fi
	$(PIP) install -e ".[dev]"

format:
	@echo "[make format] Fixing and formatting code with ruff..."
	@$(RUFF) check --fix .
	@$(RUFF) format .

lint:
	@echo "[make lint] Running ruff check and format verification..."
	@$(RUFF) check .
	@$(RUFF) format --check .

typecheck:
	@echo "[make typecheck] Running mypy..."
	@$(MYPY) config.py core infra scripts tests

security:
	@echo "[make security] Running bandit and pip-audit..."
	@$(BANDIT) -c pyproject.toml -r config.py core/ infra/ scripts/ -ll
	@$(PYTHON) -m pip_audit --desc --local

test:
	@echo "[make test] Running pytest..."
	@$(PYTEST) -v

check: lint typecheck test

audit:
	@test -x "$(SENTINEL)" || (echo "Error: the-sentinel not found at $(SENTINEL)." >&2; exit 1)
	$(SENTINEL) audit . --mode audit

audit-with-report:
	@test -x "$(SENTINEL)" || (echo "Error: the-sentinel not found at $(SENTINEL)." >&2; exit 1)
	$(SENTINEL) audit . --mode audit --output audit-report.json --output-md audit-report.md

gdrive-push:
	@echo "Pushing database, JSON configs, and reports to Google Drive..."
	@$(PYTHON) scripts/gdrive_db_sync.py
	@$(PYTHON) scripts/gdrive_jsons_sync.py
	@$(PYTHON) scripts/push_reports.py

gdrive-pull:
	@echo "Pulling latest database and JSON configs from Google Drive..."
	@$(PYTHON) scripts/gdrive_db_sync.py --pull
	@$(PYTHON) scripts/gdrive_jsons_sync.py --pull

push-reports:
	@echo "[make push-reports] Uploading generated reports to Google Drive..."
	@$(PYTHON) scripts/push_reports.py

snapshot:
	@echo "[make snapshot] Step 1: Pulling latest database and JSON configs from Google Drive..."
	@$(PYTHON) scripts/gdrive_db_sync.py --pull
	@$(PYTHON) scripts/gdrive_jsons_sync.py --pull
	@echo "[make snapshot] Step 2: Pulling remote XTB screenshot, extracting & saving snapshot..."
	@$(PYTHON) scripts/run_snapshot.py --pull-screenshot --no-push
	@echo "[make snapshot] Step 3: Pushing updated database to Google Drive..."
	@$(PYTHON) scripts/gdrive_db_sync.py --push

quality:
	@echo "[make quality] Step 1: Pulling latest JSON configs from Google Drive..."
	@$(PYTHON) scripts/gdrive_jsons_sync.py --pull
	@echo "[make quality] Step 2: Evaluating stock and ETF fundamental quality tiers..."
	@$(PYTHON) scripts/run_quality.py

quality-refresh:
	@echo "[make quality-refresh] Step 1: Pulling latest JSON configs from Google Drive..."
	@$(PYTHON) scripts/gdrive_jsons_sync.py --pull
	@echo "[make quality-refresh] Step 2: Evaluating fundamental quality tiers with forced live refresh..."
	@$(PYTHON) scripts/run_quality.py --force-refresh

analysis:
	@echo "[make analysis] Step 1: Pulling latest database from Google Drive..."
	@$(PYTHON) scripts/gdrive_db_sync.py --pull
	@echo "[make analysis] Step 2: Running portfolio analysis (using cached data)..."
	@$(PYTHON) scripts/run_analysis.py
	@echo "[make analysis] Step 3: Pushing latest database to Google Drive..."
	@$(PYTHON) scripts/gdrive_db_sync.py --push

analysis-refresh:
	@echo "[make analysis-refresh] Step 1: Pulling latest database from Google Drive..."
	@$(PYTHON) scripts/gdrive_db_sync.py --pull
	@echo "[make analysis-refresh] Step 2: Running portfolio analysis with forced live refresh..."
	@$(PYTHON) scripts/run_analysis.py --force-refresh
	@echo "[make analysis-refresh] Step 3: Pushing latest database to Google Drive..."
	@$(PYTHON) scripts/gdrive_db_sync.py --push

projections:
	@echo "[make projections] Step 1: Pulling latest database from Google Drive..."
	@$(PYTHON) scripts/gdrive_db_sync.py --pull
	@echo "[make projections] Step 2: Running portfolio wealth and growth projections..."
	@$(PYTHON) scripts/run_projections.py

dashboard:
	@echo "[make dashboard] Step 1: Pulling latest database from Google Drive..."
	@$(PYTHON) scripts/gdrive_db_sync.py --pull
	@echo "[make dashboard] Step 2: Computing dashboard overview and performance time-series..."
	@$(PYTHON) scripts/run_dashboard.py

report: report-md

report-md:
	@echo "[make report-md] Step 1: Pulling latest database and JSON configs from Google Drive..."
	@$(PYTHON) scripts/gdrive_db_sync.py --pull
	@$(PYTHON) scripts/gdrive_jsons_sync.py --pull
	@echo "[make report-md] Step 2: Running quality, analysis, dashboard, and projections..."
	@$(PYTHON) scripts/run_quality.py
	@$(PYTHON) scripts/run_analysis.py
	@$(PYTHON) scripts/run_dashboard.py
	@$(PYTHON) scripts/run_projections.py
	@echo "[make report-md] Step 3: Generating consolidated Markdown decision report..."
	@$(PYTHON) scripts/generate_portfolio_report.py md
	@echo "[make report-md] Step 4: Pushing updated database, JSON configs, and reports to Google Drive..."
	@$(PYTHON) scripts/gdrive_db_sync.py --push
	@$(PYTHON) scripts/gdrive_jsons_sync.py --push
	@$(PYTHON) scripts/push_reports.py

report-html:
	@echo "[make report-html] Step 1: Pulling latest database and JSON configs from Google Drive..."
	@$(PYTHON) scripts/gdrive_db_sync.py --pull
	@$(PYTHON) scripts/gdrive_jsons_sync.py --pull
	@echo "[make report-html] Step 2: Running quality, analysis, dashboard, and projections..."
	@$(PYTHON) scripts/run_quality.py
	@$(PYTHON) scripts/run_analysis.py
	@$(PYTHON) scripts/run_dashboard.py
	@$(PYTHON) scripts/run_projections.py
	@echo "[make report-html] Step 3: Generating consolidated HTML decision report..."
	@$(PYTHON) scripts/generate_portfolio_report.py html
	@echo "[make report-html] Step 4: Pushing updated database, JSON configs, and reports to Google Drive..."
	@$(PYTHON) scripts/gdrive_db_sync.py --push
	@$(PYTHON) scripts/gdrive_jsons_sync.py --push
	@$(PYTHON) scripts/push_reports.py

migrate:
	@echo "[make migrate] Reconciling portfolio seed JSON into SQLite database..."
	@$(PYTHON) scripts/migrate_json_to_sqlite.py

clean:
	@rm -rf reports/ build/ dist/ *.egg-info .pytest_cache .mypy_cache .ruff_cache
	@rm -f data/.temp_snapshot.json
	@echo "[make clean] Temporary files, caches, and build artifacts cleaned."

clean-venv:
	@rm -rf $(VENV)
	@echo "[make clean-venv] Virtual environment removed."