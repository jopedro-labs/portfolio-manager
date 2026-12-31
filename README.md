# portfolio-manager

![Python 3.14+](https://img.shields.io/badge/python-3.14+-3776AB?style=flat-square&logo=python&logoColor=white)
![Version](https://img.shields.io/badge/version-0.1.0-58a6ff?style=flat-square)
![SQLite](https://img.shields.io/badge/database-SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white)
![CI](https://github.com/jopedro-labs/finances-services/actions/workflows/ci.yml/badge.svg?branch=main)
![License](https://img.shields.io/badge/license-MIT-607D8B?style=flat-square)
<br />
![Linter](https://img.shields.io/badge/linter-Ruff-000000?style=flat-square&logo=ruff&logoColor=white)
![Type Check](https://img.shields.io/badge/types-mypy%20strict-2A6DB2?style=flat-square&logo=python&logoColor=white)
![Tests](https://img.shields.io/badge/tests-pytest-0A9EDC?style=flat-square&logo=pytest&logoColor=white)
![GNU Make](https://img.shields.io/badge/env-GNU%20Make-active?style=flat-square&logo=gnu-make&logoColor=white)
![Gemini AI](https://img.shields.io/badge/Gemini_AI-8E75B2?style=flat-square&logo=googlegemini&logoColor=white)
<br />
![Security](https://img.shields.io/badge/security-Bandit-D97706?style=flat-square&logo=python&logoColor=white)
![Dependencies](https://img.shields.io/badge/deps-pip--audit-2563EB?style=flat-square&logo=pypi&logoColor=white)
![Secrets](https://img.shields.io/badge/secrets-Gitleaks-DC2626?style=flat-square&logo=git&logoColor=white)

AI-driven investment portfolio manager powered by Google Gemini. Captures portfolio snapshots from XTB screenshots, applies quantitative scoring rules, generates consolidated analysis and decision reports in HTML or Markdown, and synchronizes all artifacts to Google Drive for downstream consumption by `the-oracle`.

---

## Overview

The system is built around three integrated pipelines:

**Snapshot pipeline** — pulls the latest database and JSON configs from Google Drive, reads an XTB "Open Positions" screenshot from `snapshots/` (default `snapshots/xtb_screenshot.png` or latest `.png`/`.jpg`/`.jpeg`, or pulled from Google Drive via `--pull-screenshot`), sends it to Gemini Vision, extracts structured position data, calculates sovereign totals and equity reconciliation strictly from active holdings (`quantity > 0`), persists the snapshot into the local SQLite database (`data/finances.db`), and backs it up to Google Drive.

**Quality & Analytics pipeline** — evaluates fundamental quality tiers (Tier A/B/C) for stocks and ETFs (`make quality`), analyzes portfolio ROI, look-through exposures, and opportunity scores (`make analysis`), computes ATH, drawdowns, and time-series aggregates (`make dashboard`), and runs compounding simulations (`make projections`), outputting four deterministic Markdown reports to `reports/`.

**Report-Driven Decision & Sync pipeline** — orchestrated via `make report` (`make report-md` / `make report-html`), pulls remote state, runs the four prerequisite report generators, invokes `scripts/generate_portfolio_report.py` (which loads `quality_report.md`, `analysis_report.md`, `dashboard_report.md`, and `projections_report.md` strictly as ground truth without implicit regeneration) to synthesize an executive decision report (`reports/decision_report.md` or `.html`) via Gemini AI (or local deterministic fallback), and overwrites `finances.db`, JSON configurations (`GDRIVE_DATA_FOLDER_ID`), and all generated reports (`GDRIVE_REPORTS_FOLDER_ID`) on Google Drive.

The system combines a deterministic Python engine for exact P&L, exposure calculations, and fundamental scoring with Gemini agents for multimodal vision extraction and narrative intelligence.

---

## Architecture

```text
snapshots/xtb_screenshot.png (XTB screenshot in snapshots/)
└── make snapshot
    ├── scripts/gdrive_db_sync.py --pull       ← pull latest database (fail-closed)
    ├── scripts/gdrive_jsons_sync.py --pull    ← pull portfolio.json & targets
    ├── scripts/extract_xtb_open_positions.py  ← Gemini Vision extraction
    └── scripts/run_snapshot.py                ← active positions sum + reconciliation + SQLite + GDrive push
        └── data/finances.db

data/finances.db
├── make quality       → scripts/run_quality.py               → reports/quality_report.md
├── make analysis      → scripts/run_analysis.py              → reports/analysis_report.md
├── make dashboard     → scripts/run_dashboard.py             → reports/dashboard_report.md
├── make projections   → scripts/run_projections.py           → reports/projections_report.md
└── make report        → (pull → 4 prerequisite reports → synthesize → push)
    ├── scripts/generate_portfolio_report.py                  → reports/decision_report.md / .html
    └── scripts/push_reports.py                               → Google Drive (GDRIVE_REPORTS_FOLDER_ID)
```

### Gemini Agents (`.gemini/agents/`)

| Agent      | Responsibility                                                        |
|------------|-----------------------------------------------------------------------|
| `analyst`  | Applies `data/rules.md` — scores, tiers, recommendations, projections |
| `reporter` | Renders the final decision report in HTML or Markdown                 |

---

## File Map

| Path                                                | Description                                                                        |
|-----------------------------------------------------|------------------------------------------------------------------------------------|
| `snapshots/xtb_screenshot.png`                      | Drop XTB "Open Positions" screenshot in `snapshots/` before `make snapshot`        |
| `data/portfolio.json`                               | Master list of holdings — ISIN, tickers, quantity, average buy price (local-only)  |
| `data/portfolio_targets.json`                       | Target allocation (%) per asset — drives rebalancing scores (local-only)           |
| `data/rules.md`                                     | Single source of truth: scoring formulas, decision matrix, projections, governance |
| `data/finances.db`                                  | SQLite database: master assets, snapshots, fundamental history, and metrics        |
| `data/etf_cache.json`                               | JustETF fundamental and composition cache (local-only, ignored by Git)             |
| `snapshots/`                                        | Historical snapshot backups (local-only, excluded from Git)                        |
| `scripts/extract_xtb_open_positions.py`             | Gemini Vision extraction → parses positions from `snapshots/` (or GDrive)          |
| `scripts/run_snapshot.py`                           | Active-holdings persistence to SQLite + equity reconciliation + GDrive sync        |
| `scripts/run_quality.py`                            | Fundamental quality tier evaluation (Tier A/B/C) + quality report generator        |
| `scripts/run_analysis.py`                           | Opportunity scoring, policy exposure caps validation & analysis report             |
| `scripts/run_dashboard.py`                          | Portfolio ATH, maximum drawdowns, time-series metrics & dashboard report           |
| `scripts/run_projections.py`                        | Multi-horizon compound growth and wealth accumulation simulations                  |
| `scripts/generate_portfolio_report.py`              | Synthesizes decision report from 4 prerequisite reports (AI or fallback)           |
| `scripts/gdrive_db_sync.py`                         | SQLite database synchronization with Google Drive (`--push` / `--pull`)            |
| `scripts/gdrive_jsons_sync.py`                      | JSON configs synchronization with Google Drive (`--push` / `--pull`)               |
| `scripts/push_reports.py`                           | Overwrites generated Markdown/HTML reports on Google Drive without duplicates      |
| `scripts/migrate_json_to_sqlite.py`                 | Portfolio configuration seed reconciliation into SQLite database                   |
| `scripts/run_local_pipeline.py` | Local runner for `make snapshot` + `make report` (locked) |
| `systemd/finances-manager-pipeline.{service,timer}` | Tue/Fri 22:00 `systemd --user` runner |
| `reports/`                                          | Generated reports — `decision_report.md`, `.html`, and 4 prerequisite reports      |
| `audit-report.{json,md}` | Local `the-sentinel` audit outputs (gitignored) |
| `config.py`                                         | Centralised settings via `pydantic-settings` (paths, limits, env vars)             |
| `.env`                                              | Local environment variables (not committed; template in `.env.example`)            |

---

## Data Privacy & Git Security Boundaries

This repository strictly separates code logic from confidential personal investment data. The following paths are **local-only and gitignored**:

- `data/finances.db` and all SQLite database journals (`*.db`, `*.db-shm`, `*.db-wal`, `*.sqlite*`).
- `data/*.json` containing personal portfolio compositions and target weights (`portfolio.json`, `portfolio_targets.json`).
- `snapshots/` containing raw snapshot archives.
- `reports/` containing generated reports with account valuations and P&L balances.
- `input/` containing raw broker screenshots with account numbers.
- `logs/` and `*.log` runtime log artifacts.
- Local companion checkouts (`core-services/`, `finances-services/`, `the-sentinel/`).
- Generated sentinel audit reports (`audit-report*.json`, `audit-report*.md`) and key material
  (`*.pem`, `*.key`, `*.p12`).
- Loose screenshot and image files (`*.png`, `*.jpg`, `*.jpeg`) outside tracked test fixtures (`!tests/fixtures/**`).
- Runtime cache files such as `data/etf_cache.json` and temporary snapshots (`data/.temp_snapshot.json`).
- `.env` and `.env.*` variants containing private Google Drive folder identifiers and webhooks (`!.env.example` remains tracked).

**Credential Isolation:**
All OAuth2 credentials, Drive tokens, and Gemini API keys are resolved exclusively from external system locations (`~/.config/credentials/` via `CORE_LIB_CONFIG_DIR` / `CONFIG_DIR`) with restrictive permissions (`chmod 600`). The repository does not include, create, or fall back to any local `secrets/` directory. Runtime initialization via `Settings.ensure_directories()` strictly manages operational directories (`data/`, `input/`, `reports/`, and `snapshots/`).

Only sanitized templates (`.env.example`), test fixtures, rules, and Python engines are tracked.

---

## Setup

### 1. Install dependencies

Requires **Python >= 3.14**. `portfolio-manager` depends on two companion libraries —
[`core-services`](https://github.com/jopedro-labs/core-services) (with `gdrive` extra) and
[`finances-services`](https://github.com/jopedro-labs/finances-services) — and optionally
integrates with [`the-sentinel`](https://github.com/jopedro-labs/the-sentinel) for baseline
audits. Clone them alongside this repository:

```bash
git clone https://github.com/jopedro-labs/core-services.git ../core-services
git clone https://github.com/jopedro-labs/finances-services.git ../finances-services
# Optional: clone the-sentinel alongside for local `make audit` runs
git clone https://github.com/jopedro-labs/the-sentinel.git ../the-sentinel

# Create the virtual environment and install companion packages + dev extras
make venv
make install
```

Or install manually inside your activated Python 3.14+ virtual environment:

```bash
pip install -e "../core-services[gdrive]"
pip install -e "../finances-services"
pip install --no-build-isolation -e "../the-sentinel"  # optional, for `make audit`
pip install -e ".[dev]"
```

`make install` automatically detects nested (`./`) or sibling (`../`) checkouts of
`core-services`, `finances-services`, and `the-sentinel`.

### 2. Configure environment and credentials

Credentials and paths are centralized under `CONFIG_DIR` (or `CORE_LIB_CONFIG_DIR`, defaulting to `~/.config`) and supplemented by `.env`:

- **Google Drive Client Secret:** `${CONFIG_DIR}/credentials/google/client_secret.json` *(overridable via `GDRIVE_CREDENTIALS_PATH` / `GDRIVE_CREDENTIALS_FILE`)*
- **Google Drive Token:** `${CONFIG_DIR}/credentials/google/gdrive_token.json` *(overridable via `GDRIVE_TOKEN_PATH` / `GDRIVE_TOKEN_FILE`)*
- **Google Drive Environment File (`systemd`):** `${CONFIG_DIR}/credentials/google/gdrive.env` *(optional `EnvironmentFile` loaded by the systemd user service)*
- **Gemini API & Model Configuration:** `${CONFIG_DIR}/credentials/gemini/api.env` *(or `GEMINI_ENV_PATH`; strictly loaded — `GEMINI_API_KEY` and `GEMINI_MODEL` are not read from `.env` and have no defaults)*
- **Discord Webhook:** `${CONFIG_DIR}/credentials/discord/discord.env` or `INFRA_ALERTS_DISCORD_WEBHOOK` *(optional)*

Google Drive folder targets used by the sync scripts:

- `GDRIVE_DATABASE_FOLDER_ID` — canonical target folder for `scripts/gdrive_db_sync.py` (`data/finances.db`).
- `GDRIVE_DATA_FOLDER_ID` — target folder for `scripts/gdrive_jsons_sync.py` (`data/*.json`).
- `GDRIVE_SNAPSHOTS_FOLDER_ID` — dedicated folder for snapshots/screenshots (fallback for `GDRIVE_XTB_OPEN_POSITIONS_FOLDER_ID`).
- `GDRIVE_REPORTS_FOLDER_ID` — target folder for `scripts/push_reports.py` (`reports/*.md`, `reports/*.html`).
- `GDRIVE_XTB_OPEN_POSITIONS_FOLDER_ID` — optional folder for XTB open-positions screenshot sync.

To configure local repository settings via `.env`:

```bash
cp .env.example .env
```

Edit `.env` and fill in your local repository settings (keeping `GEMINI_API_KEY` and `GEMINI_MODEL` in `${CONFIG_DIR}/credentials/gemini/api.env`):

```env
CONFIG_DIR=~/.config

GDRIVE_DATA_FOLDER_ID=[REDACTED]
GDRIVE_SNAPSHOTS_FOLDER_ID=[REDACTED]
GDRIVE_REPORTS_FOLDER_ID=[REDACTED]
MAX_OTHER_SECTOR_ALLOCATION_PCT=25.0
```

See `.env.example` and `config.py` for the full list of supported overrides (database path, cache TTLs, exposure caps, scoring weights, snapshot freshness window, and projection parameters).

### 3. Configure Google Drive (OAuth2)

1. Go to [Google Cloud Console](https://console.cloud.google.com/) and create a project.
2. Enable the **Google Drive API**.
3. Create an **OAuth 2.0 Client ID** (application type: Desktop app).
4. Download the JSON key and place it at the centralized external path with restrictive permissions:
   ```bash
   mkdir -p ~/.config/credentials/google
   mv client_secret.json ~/.config/credentials/google/client_secret.json
   chmod 600 ~/.config/credentials/google/client_secret.json
   ```
5. Generate or re-authorize the OAuth2 token explicitly via browser flow (automated sync scripts
   run in non-interactive fail-fast mode via `core-services` default
   `allow_interactive_login=False` and exit non-zero if the token is missing, expired, or revoked):
   ```bash
   .venv/bin/python3 -c \
     "from core_services.gdrive import get_google_service_credentials; \
      get_google_service_credentials(allow_interactive_login=True)"
   chmod 600 ~/.config/credentials/google/gdrive_token.json
   ```

### 4. CI & Local Runner Migration

`.github/workflows/ci.yml` runs quality checks, tests, and pinned secret scans on pushes and pull
requests without requiring private repository PATs (companion repositories `core-services`,
`finances-services`, and `the-sentinel` are checked out directly).

`.github/workflows/finances-workflow.yml` has been removed. Operational pipeline runs
(`make snapshot` followed by `make report`) execute locally via
`scripts/run_local_pipeline.py` and the `systemd --user` units under `systemd/`, using
external credentials in `~/.config/credentials/`.

---

## Usage

### 1. Capture a snapshot

Place an XTB "Open Positions" screenshot in `snapshots/` (default `snapshots/xtb_screenshot.png`,
or any `.png`/`.jpg`/`.jpeg`), then run:

```bash
make snapshot
```

This pulls the latest database and JSON configs from Google Drive, sends the screenshot to Gemini
Vision, extracts active positions, validates market value strictly from active holdings
(`quantity > 0`), performs reconciliation against equity minus cash, persists the result to SQLite
(`data/finances.db`), and syncs the updated database back to Google Drive (fail-closed).

Direct CLI flags for `scripts/run_snapshot.py`:
- `--screenshot <file>`: use a specific filename in `snapshots/` or explicit path.
- `--pull-screenshot`: download the screenshot from Google Drive into `snapshots/` first.
- `--no-push`: skip the internal Google Drive database push (used by `make snapshot`).

### 2. Run Fundamental Quality Audit

```bash
make quality          # Pulls JSON configs, evaluates fundamental tiers → reports/quality_report.md
make quality-refresh  # Same as above, forcing live API fetch (bypassing local cache)
```

### 3. Run Portfolio Performance & Opportunity Analysis

```bash
make analysis         # Pulls DB, evaluates performance & exposure caps → reports/analysis_report.md, pushes DB
make analysis-refresh # Same as above, forcing live API refresh (bypassing local cache)
```

### 4. Run Dashboard Metrics & Time-Series

```bash
make dashboard        # Pulls DB, computes ATH, drawdowns & asset evolution → reports/dashboard_report.md
```

### 5. Run Long-Term Wealth Projections

```bash
make projections      # Pulls DB, simulates 10/20/30-year compound growth → reports/projections_report.md
```

### 6. Generate Consolidated Decision Report

```bash
make report       # Full pipeline (Markdown) — saved to reports/decision_report.md
make report-md    # Full pipeline (Markdown) — explicit target aliased by make report
make report-html  # Full pipeline (HTML)     — saved to reports/decision_report.html
```

Each target pulls the latest DB and JSON configs from Google Drive, generates all four prerequisite reports (`quality`, `analysis`, `dashboard`, `projections`), synthesizes the consolidated decision report via `scripts/generate_portfolio_report.py`, and pushes the updated DB, JSON configs, and reports back to Google Drive.

### 7. Google Drive Synchronization

```bash
make gdrive-pull   # Pull latest database and JSON configs from Google Drive
make gdrive-push   # Push local database, JSON configs, and reports to Google Drive
make push-reports  # Overwrite generated Markdown/HTML reports on Google Drive (GDRIVE_REPORTS_FOLDER_ID)
```

Direct CLI invocations (both sync scripts default to `--push` when no flag is provided):

```bash
.venv/bin/python3 scripts/gdrive_db_sync.py [--push | --pull]
.venv/bin/python3 scripts/gdrive_jsons_sync.py [--push | --pull]
.venv/bin/python3 scripts/push_reports.py
```

**Fail-Fast Push & Edge-Case Behavior:**

- **`scripts/gdrive_db_sync.py` (`--push` / default):** Connects to `GDRIVE_DATABASE_FOLDER_ID` (failing closed with `sys.exit(1)` if unset) and uploads `data/finances.db` with `overwrite=True`. Logs an explicit error and exits with `sys.exit(1)` if `GDriveService` initialization fails, OAuth authentication fails (`GoogleAuthError` / `FileNotFoundError`), or `upload_file(...)` raises or returns `None`, ensuring `make gdrive-push` and shell callers stop immediately on failure. If local `data/finances.db` does not exist, logs a warning and exits `0`.
- **`scripts/gdrive_jsons_sync.py` (`--push` / default):** Uploads every `data/*.json` file in sorted order to `GDRIVE_DATA_FOLDER_ID` with `overwrite=True` and inspects each returned Drive file ID (`str | None`). Fails fast with `sys.exit(1)` on service initialization failure or auth errors (`GoogleAuthError` / `FileNotFoundError`). Tracks per-file upload failures, logs an explicit error for each failed file plus a failure summary, only logs `All JSON configuration files uploaded successfully.` when every targeted file succeeds, and exits with `sys.exit(1)` if one or more files fail. If no `data/*.json` files are present, logs an informational message and exits `0` without logging upload success.
- **`scripts/push_reports.py`:** Validates `GDRIVE_REPORTS_FOLDER_ID`, `reports/`, and non-empty report files, exiting `1` if configuration/files are missing or any upload fails.
- **`--pull` fail-closed behavior:** `scripts/gdrive_db_sync.py --pull` exits `1` on service
  initialization failure, auth errors (`GoogleAuthError` / `FileNotFoundError`), or when
  `download_file()` returns `False` (preventing an empty runner DB from overwriting remote
  `finances.db`). Pass `--allow-missing` to explicitly allow starting fresh. `scripts/gdrive_jsons_sync.py --pull` exits `1` if any targeted JSON fails to download.

Run `make gdrive-push` after local changes (`make migrate` or manual edits to `data/portfolio*.json`) before running any workflow that starts with `--pull`, so local state is not overwritten by an earlier remote version.

### 8. Database Reconciliation & Migration

```bash
make migrate      # Reconciles assets from data/portfolio.json into the SQLite database
```

After reconciling local seed data with `make migrate`, push the updated database and JSON configs via `make gdrive-push` before running `make report` (which pulls remote state first).

### 9. Local Runner & `systemd --user` Automation

`scripts/run_local_pipeline.py` executes `make snapshot` followed by `make report`
sequentially with:

- **Concurrency lock (`fcntl.flock`):** Acquires an exclusive non-blocking lock
  (`$XDG_RUNTIME_DIR/portfolio-manager-pipeline.lock`, falling back to the system temp
  directory, overridable via `--lock-file`). Overlapping runs abort with exit code `75`
  before invoking `make`, preventing concurrent Google Drive races and avoiding premature
  `OnSuccess=the-oracle-ingestion.service` triggers.
- **Fail-fast sequential execution:** Stops immediately if `make snapshot` exits non-zero
  without invoking `make report`.
- **Structured logging:** Uses `core_services.logger` for stage start, duration, lock state,
  and exit status (`SyslogIdentifier=finances-manager-pipeline` under `systemd`).

Run manually or dry-run target wiring (`make -n`):

```bash
.venv/bin/python3 scripts/run_local_pipeline.py --dry-run
.venv/bin/python3 scripts/run_local_pipeline.py
```

Install and enable the scheduled `systemd --user` units under `systemd/` (Tue/Fri
`22:00`, chaining into `the-oracle-ingestion.service` on success):

```bash
ln -sf "$(pwd)/systemd/finances-manager-pipeline.service" ~/.config/systemd/user/
ln -sf "$(pwd)/systemd/finances-manager-pipeline.timer" ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now finances-manager-pipeline.timer

# Trigger an immediate one-shot run or inspect logs
systemctl --user start finances-manager-pipeline.service
journalctl --user -u finances-manager-pipeline.service -n 50 --no-pager
```

---

## Report Structure

Every consolidated decision report contains three mandatory sections:

**Section 1 — Macro Summary**
Portfolio KPIs (total market value from active holdings, cash/liquidity, total account equity, invested capital, unrealised P&L), look-through exposure breakdown by country, sector, and company, ATH/drawdown tracking, and historical trajectory.

**Section 2 — Holdings & Recommendations**
Per-asset table sorted by score (descending), showing quantity, cost basis, current value, weight %, target %, allocation gap, quality tier, valuation status, score (4 decimals), and recommendation badge: `BUY`, `BUY (Fractional)`, `HOLD`, `HOLD/REBAL`, or `SELL`. Active positions (`quantity > 0`) and watchlist items (`quantity == 0`) are visually separated.

**Section 3 — Projections**
3×3 scenario matrix across 10, 20, and 30-year horizons at conservative (5%), realistic (8%), and optimistic (11%) annual returns, based on current active holdings market value, default recurring contributions (`€300/month`), and inflation adjustment (`2%/year`, showing both nominal and real values).

---

## Scoring Model

### Stocks

| Criterion                             | Weight |
|---------------------------------------|--------|
| Dip Score (discount from recent peak) | 25%    |
| Forward P/E Growth Multiplier         | 25%    |
| 52-Week Range Positioning             | 15%    |
| Allocation Gap                        | 35%    |

### ETFs

| Criterion             | Weight |
|-----------------------|--------|
| Dip Score             | 30%    |
| Cost Efficiency (TER) | 20%    |
| Allocation Gap        | 50%    |

### Exposure Limits

| Limit                      | Ceiling |
|----------------------------|---------|
| Per country                | 60%     |
| Technology sector          | 40%     |
| Other individual sectors   | 25%     |
| Per company (look-through) | 15%     |

Violations apply score penalty multipliers to affected assets. See `data/rules.md` for all authoritative scoring formulas, quality tier thresholds, and decision matrix rules.

---

## Data Governance

- `market_value_eur` and `net_profit_eur` from XTB are **sovereign** — never recalculated from external quotes.
- `total_cost_eur = market_value_eur − net_profit_eur` (captures real FX at acquisition).
- `total_market_value_eur` strictly sums active holdings (`quantity > 0`) and never includes `free_funds_eur`.
- Before editing or overwriting any file on Google Drive outside automated pipelines, follow the governance protocol in Section 6 of `data/rules.md`.

---

## Code Quality & Baseline Standards

### Baseline Status (`the-sentinel`)

This repository targets **Python >= 3.14** (`requires-python = ">=3.14"`, Ruff
`target-version = "py314"`, Mypy `python_version = "3.14"` in strict mode, and CI on Python
`3.14`) and integrates with **`the-sentinel` (`make audit`)** across baseline checks:

- `drift` (`baseline-v1` configuration alignment)
- `ruff` (linting & formatting)
- `mypy` (strict static type checking)
- `bandit` (static security analysis)
- `pip-audit` (dependency vulnerability scanning)
- `gitleaks` (secret detection)

Audit outputs (`audit-report.json`, `audit-report.md`) are generated locally and gitignored.

### Local Commands

```bash
make format            # Auto-fix lint issues and format code with ruff
make lint              # Run ruff check and ruff format --check
make typecheck         # Run strict mypy static type checks
make test              # Run automated pytest test suite
make check             # Run lint, typecheck, and test
make security          # Run bandit and pip-audit (fail-closed)
make audit             # Run the-sentinel in audit mode against the current repository
make audit-with-report # Run the-sentinel audit and write local audit-report.{json,md}
make clean             # Remove reports/, caches, temp snapshot, and build artifacts
make clean-venv        # Remove .venv directory
```

| Tool           | Purpose                                              | Config                           |
|----------------|------------------------------------------------------|----------------------------------|
| `pytest`       | Automated unit testing & regression suite            | `pyproject.toml`                 |
| `ruff`         | Linting, import sorting, style (`py314`, 100 chars)  | `pyproject.toml`                 |
| `mypy`         | Static type checking (`strict = true`, Python 3.14)  | `pyproject.toml`                 |
| `bandit`       | Static security vulnerability scan                   | `pyproject.toml`                 |
| `pip-audit`    | Dependency vulnerability scanning                    | CLI flags / `Makefile`           |
| `gitleaks`     | Git history & working-tree secret scanning           | CI / `the-sentinel`              |
| `the-sentinel` | Baseline drift, quality, security, and secret audit  | `Makefile` (`audit*` targets)    |

The CI workflow (`.github/workflows/ci.yml`) runs on every push and pull request to `main` with
top-level `permissions: {}` and two read-only jobs:
- `quality-and-tests` (Python `3.14`): `ruff`, `mypy`, `bandit`, `pip-audit --desc --local
  --skip-editable`, and `pytest --tb=short`.
- `secret-scan`: full-history secret detection via pinned Gitleaks `v8.30.1` (SHA-256 verified).

---

## Requirements

- Python `>= 3.14`
- `core-services[gdrive]` — shared logging, config helpers, file utils, and Google Drive client
- `finances-services` — financial data collectors and market interfaces
- `fastparquet` — high-performance parquet data serialization
- `google-genai` — Gemini AI multimodal client
- `pydantic` & `pydantic-settings` — schema validation and configuration management
- `python-dotenv` — environment variable loading
- `pandas` & `yfinance` — portfolio analytics and market quote fetching
- Dev / audit extras (`[dev]`, `[sentinel]`): `ruff`, `mypy`, `pytest`, `pytest-cov`, `bandit`,
  `pip-audit`, `gitleaks`, and `the-sentinel`

---

## License

Distributed under the MIT License. See [LICENSE](LICENSE).

Developed and maintained by **João Pedro** ([@JoPedro15](https://github.com/JoPedro15)).

> *Fueled by Espresso, CrossFit WODs, and powered by Gemini AI.* ☕🏋️‍♂️🤖
