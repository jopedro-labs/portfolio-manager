# Portfolio Manager — Project Context & Workspace Instructions

## 1. Business & Investment Rules Authority
- **Single Source of Truth:** Read `data/rules.md` for all quantitative scoring rules, exposure policy limits, fundamental quality criteria (Tier A/B/C), valuation definitions, decision matrix recommendations (BUY, HOLD, SELL), 3×3 projection engine formulas, FX conversion rules, report layout specifications, and long-term investment strategy.
- Do **not** duplicate or hardcode rule parameters in prompts or secondary documentation. When evaluating portfolio decisions or generating reports, always reference and follow `data/rules.md` strictly.

## 2. Repository Overview & Architecture
- **Domain:** Personal investment portfolio management, valuation tracking, deterministic scoring, and executive reporting.
- **Primary Source of Truth (Runtime):** SQLite database at `data/finances.db` (tables: `portfolio_snapshots`, `asset_snapshots`, `assets`, `asset_fundamentals`, `opportunities`, `opportunity_asset_metrics`).
- **Report-Driven Pipeline:**
  - `scripts/run_snapshot.py`: Ingests broker screenshots (via Gemini Vision API), computes sovereign portfolio totals strictly from active holdings (`quantity > 0`), reconciles with account equity, and persists to SQLite.
  - `scripts/run_analysis.py`: Computes deterministic opportunity scores, rebalancing gaps, and exposure limits based on `data/portfolio_targets.json`.
  - `scripts/run_dashboard.py`: Computes historical valuation trajectories, peak ATH, and drawdown tracking.
  - `scripts/run_projections.py`: Simulates 10, 20, and 30-year wealth compounding across 3 scenarios.
  - `scripts/run_quality.py`: Evaluates fundamental asset quality tiers and persists fundamental history.
  - `scripts/generate_portfolio_report.py`: Synthesizes the daily executive report (`reports/decision_report.md` / `.html`) strictly from the four prerequisite Markdown reports.

## 3. Confidentiality & Data Sovereignty Guardrails
- **Strictly Local & Gitignored Paths (Never Commit or Expose):**
  - `data/finances.db` (and all SQLite journals: `*.db-shm`, `*.db-wal`, `*.sqlite*`)
  - `data/*.json` (including personal allocations in `portfolio.json` and `portfolio_targets.json`)
  - `snapshots/` (historical snapshot backups)
  - `reports/` (all generated executive reports containing personal balances and profit figures)
  - `input/` (broker screenshots containing account numbers and trades)
  - `.env` and `.env.*` variants (API keys, Google Drive folder identifiers, webhooks)
- **External Credentials Only:** Google OAuth2 credentials, Drive tokens, and Gemini API keys
  live exclusively under `${CONFIG_DIR}/credentials/` (`~/.config/credentials/`), never in a
  local `secrets/` directory.
- **Public Templates Only:** Only commit `.env.example` and documentation files.

## 4. Google Drive Governance Protocol
- For **any** modification, upload, or deletion of remote files on Google Drive (`finances.db`, `portfolio.json`, `portfolio_targets.json`):
  1. Present the exact action and file diff in chat beforehand.
  2. Request explicit authorization from the user.
  3. Execute the synchronization (`scripts/gdrive_db_sync.py` or `scripts/gdrive_jsons_sync.py`) **only after** direct approval.

## 5. Engineering Standards & Quality Gates
- **Language Standards:**
  - **Conversation / Chat:** Always respond in European Portuguese (PT-PT).
  - **Codebase Artifacts:** Write all code, comments, docstrings, variable/function names, and documentation strictly in English.
- **Type Safety & Linting:**
  - Mandatory Python type annotations on all variables and function signatures.
  - Strict adherence to quality gates: `ruff check .`, `ruff format --check .`, `mypy .`, and
    `pytest`.
- **Logging Standards:** Use `core_services.logger` instead of `print()` across `core/` and
  `scripts/`.
