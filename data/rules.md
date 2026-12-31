# Portfolio Manager — Business Rules

Deterministic analysis engine, SQLite data governance, and rules-based investment portfolio management.

---

## 1. Calculation Rules and Quantitative Scoring Engine

### Deterministic Method (Quantitative Score)

Calculates an objective priority score from 0.0000 to 1.0000 for each asset (Holdings and Watchlist), combining technical discount, valuation/cost efficiency, and rebalancing discipline (`Allocation Gap`).

#### Stock Strategy

| Criterion | Weight | Description |
|---|---|---|
| **Dip Score** | 25% | Magnitude of the discount from recent peaks via a trapezoidal curve (penalises uncontrolled drops — *falling knives*) |
| **Forward P/E Growth Multiplier** | 25% | Bonus when Forward P/E < Trailing P/E (earnings acceleration) |
| **52-Week Range Positioning** | 15% | Current price position within the 52-week low/high range |
| **Allocation Gap** | 35% | Positive deviation (`target_allocation_pct` - `current_allocation_pct`) — enforces rebalancing discipline |

**Reference parameters:**
* `dip_min_pct`: **5%** — minimum threshold to trigger a dip score
* `dip_max_pct`: **20%** — above this threshold a falling-knife penalty applies
* `alloc_gap_max_pct`: **10%** — maximum positive gap for linear normalisation (`gap_score = 0.0` when at or above target)
* `pe_growth_multiplier`: **2.4** — scales the Forward vs. Trailing P/E growth bonus
* `pe_neutral_score`: **0.6** — base score in the P/E neutral region
* `range_bottom_band`: **30%** — below this position in the 52w range $\rightarrow$ maximum score (`1.0000`)

#### ETF Strategy

| Criterion | Weight | Description |
|---|---|---|
| **Dip Score** | 30% | Technical discount score and entry opportunity |
| **Cost Efficiency / TER** | 20% | Total Expense Ratio — the lower, the higher the score (`0.0000` if `TER >= 0.50%`) |
| **Allocation Gap** | 50% | Deviation from target weight, normalised by 15% tolerance |

**Reference parameters:**
* `ter_low_pct`: **0.10%** — optimal TER (`1.0000` cost score)
* `ter_high_pct`: **0.50%** — ceiling TER (`0.0000` cost score; e.g., thematic ETFs at `0.55%`)
* `alloc_gap_normalizer_pct`: **15%** — normalises structural core gaps vs. smaller thematic sleeves

#### Global Exposure Limits (Policy Limits)

| Limit | Ceiling | Scope |
| :--- | :---: | :--- |
| Country ceiling | **60.0%** | Direct stocks + ETF look-through (`country_breakdown`) |
| Technology sector ceiling | **40.0%** | Consolidated Technology sector exposure |
| Other sectors ceiling | **25.0%** | Per individual non-Tech sector (configured via `MAX_OTHER_SECTOR_ALLOCATION_PCT`) |
| Per company ceiling | **15.0%** | Consolidated look-through (direct stocks + ETF top holdings) |

Any breach applies a Penalty Factor (`< 1.00`) multiplier directly to the asset's final quantitative score (`1.00` when compliant).

---

## 2. Qualitative Method (Fundamental Quality & Decision Matrix)

Generates deterministic and AI-enriched recommendations (`BUY`, `BUY (Fractional)`, `HOLD`, `HOLD/REBAL`, `SELL`) by crossing the quantitative **Quality Score (0–100)**, valuation status, and allocation gap.

### Quality Score & Tier Classification (0–100 Scale)

The engine computes a deterministic `quality_score` (0 to 100) stored in `asset_fundamentals` and maps it to three tiers:

| Tier | Score Range | Stock Criteria | ETF Criteria |
| :--- | :---: | :--- | :--- |
| **Tier A** — Core / Compounder | `80 – 100` | Net Margin $\ge 15\%$, positive YoY revenue & earnings growth, positive Free Cash Flow (FCF), conservative leverage, consolidated moat | Low TER ($\le 0.20\%$), massive AUM ($> \text{€}10\text{B}$), inception $> 5$ years, physical replication |
| **Tier B** — Solid / Satellite | `50 – 79` | Profitable (Net Margin $\ge 5\%$) with minor headwinds (e.g., temporary YoY earnings contraction, negative FCF capex cycle, or slower top-line growth) | Competitive TER ($\le 0.30\%$), high liquidity (AUM $> \text{€}1\text{B}$), physical replication (including younger factor/EM funds) |
| **Tier C** — Thematic / Speculative | `< 50` | Net Margin $< 5\%$ or negative, deteriorating fundamentals, or excessive debt | High cost (TER $> 0.50\%$), narrow thematic concentration ($< 50$ holdings), or high 1Y volatility ($> 25\%$) |

> **Thematic ETF Rule:** Thematic ETFs (`DFEN.DE`, `NUKL.DE`) classified as **Tier C** strictly due to $\text{TER} = 0.55\%$ and thematic concentration are capped at their strategic risk budget ($\le 11\%$ combined) and assigned `HOLD` when at target weight—never `BUY` above target, and only `SELL` if the structural macro thesis invalidates or capital rotation into higher-conviction **Tier A/B** assets is triggered.

### Valuation Classification

| Status | Criterion |
| :--- | :--- |
| **Undervalued** | Forward/Trailing P/E below historical 5Y average or meaningful discount to sector/growth ($\text{PEG} < 1.0$) |
| **Fair Value** | Multiples aligned with historical averages and earnings trajectory |
| **Overvalued** | Stretched multiples (Trailing $\text{P/E} > 30$ or $\text{PEG} > 2.5$) relative to near-term earnings growth |

### Mandatory Thesis Mapping

For every active holding and watchlist asset, output:

* **Bull Case (Catalysts):** 2–3 empirical growth or quality drivers (margins, revenue growth, AUM/TER, balance sheet)
* **Bear Case (Risks):** 2–3 concrete risks (earnings contraction, FCF burn, high multiples, concentration, or TER drag)

### Decision Matrix

| Tier | Valuation | Allocation Status | Recommendation | Urgency | Confidence |
| :--- | :--- | :--- | :--- | :---: | :---: |
| **Tier A** | Undervalued / Fair Value | Under-allocated ($\text{Gap} < 0$) | `BUY` | MEDIUM / HIGH | High (`5/5 · 100%`) |
| **Tier A** | Overvalued | Under-allocated ($\text{Gap} < 0$) | `BUY (Fractional)` | LOW | Medium (`3/5 · 60%`) |
| **Tier B** | Undervalued / Fair Value | Under-allocated ($\text{Gap} < 0$) | `BUY` | MEDIUM | Medium (`3/5 · 60%`) |
| **Tier B** | Overvalued | Unopened / Under-allocated | `BUY` (watchlist entry) or `BUY (Fractional)` | LOW / MEDIUM | Medium (`3/5 · 60%`) |
| **Tier A / B** | Any | At Target or Overweight ($\text{Gap} \ge 0$) | `HOLD` (or `HOLD/REBAL` if $\text{Gap} > +5\%$) | LOW | Medium–High (`3–4/5`) |
| **Tier C** (Thematic ETF) | Fair Value / Undervalued | At Target ($\text{abs}(\text{Gap}) \le 0.5\%$) | `HOLD` (pending rotation) | LOW | Medium-High (`3.5/5 · 70%`) |
| **Tier C** (Stock or Overweight ETF) | Overvalued / Deteriorating | Overweight or Thesis Broken | `SELL` | HIGH | High (`4–5/5 · 80–100%`) |

---

## 3. Long-Term Projection Engine

### Base Parameters

| Parameter | Value |
| :--- | :--- |
| Time horizons ($t$) | `10`, `20`, and `30` years |
| Conservative scenario ($\text{CAGR}$) | **5.0%** |
| Realistic scenario ($\text{CAGR}$) | **8.0%** |
| Optimistic scenario ($\text{CAGR}$) | **11.0%** |
| Recurring contribution ($\text{PMT}$) | **€300.00/month** (€3,600.00/year) |
| Annual inflation adjustment | **2.0%** per year |
| Baseline Present Value ($\text{PV}$) | Latest `total_market_value_eur` (active holdings only; excludes `free_funds_eur`) |

### Calculation Formulas

1. **Growth of current portfolio value ($\text{PV}$):**
   $$FV_{\text{lump}} = PV \times (1 + r)^t$$

2. **Compounding of recurring monthly contributions ($\text{PMT}$):**
   $$r_{\text{monthly}} = (1 + r)^{\frac{1}{12}} - 1, \quad n = t \times 12$$
   $$FV_{\text{pmt}} = PMT \times \left[ \frac{(1 + r_{\text{monthly}})^n - 1}{r_{\text{monthly}}} \right]$$

3. **Total nominal value:**
   $$FV_{\text{total}} = FV_{\text{lump}} + FV_{\text{pmt}}$$

4. **Total real value (today's purchasing power):**
   $$FV_{\text{real}} = \frac{FV_{\text{total}}}{(1 + 0.02)^t}$$

---

## 4. FX Rules, SQLite Persistence & Pipeline Architecture

### Acquisition Cost & Sovereign Values

* **Sovereign broker figures:** `value_eur` (`market_value_eur`) and `unrealized_pnl_eur` (`net_profit_eur`) extracted from XTB "Open Positions" are sovereign and never overwritten by external quote conversions.
* **Real FX Cost Basis:** `invested_eur = value_eur - unrealized_pnl_eur`.
* **Liquidity Separation:** `total_market_value_eur` sums strictly active positions ($\text{quantity} > 0$). Uninvested cash (`free_funds_eur`) is stored in `currencies_rate_json` and summed only into `account_equity_eur = total_market_value_eur + free_funds_eur`.

### Official Data Sources & Persistence (`data/finances.db`)

| Stage / Layer | Source / Pipeline | Outputs / Artifacts |
| :--- | :--- | :--- |
| **Portfolio Ingestion** | XTB Screenshot $\rightarrow$ `portfolio_snapshots` & `asset_snapshots` | Sovereign EUR valuations, FX rates (`EURUSD`), free funds, historical ATH & drawdown tracking |
| **Market & Fundamentals** | Yahoo Finance & JustETF $\rightarrow$ `assets`, `asset_fundamentals`, `*_fundamental_history` | Quotes, P/E, PEG, margins, FCF, D/E, 52w range, TER, AUM, country/sector look-through |
| **Opportunity & Scoring** | Deterministic Engine $\rightarrow$ `opportunities` & `opportunity_asset_metrics` | Ranked quantitative scores, allocation gaps, and rule-based recommendations |
| **Prerequisite Reports** | `reports/{quality,analysis,dashboard,projections}_report.md` | Ground-truth intermediate outputs consumed by `generate_portfolio_report.py` |

---

## 5. Mandatory Daily Consolidated Report Format (`decision_report`)

### Section 1 — Macro Summary & Historical Evolution

* **KPIs:** Total Market Value (`€`) with ETF vs. Stock split (`%`), Uninvested Cash (`€`), Total Account Equity (`€`), Total Invested Capital (`€`), Unrealized P&L (`€` and `%`), All-Time High (`ATH`), Current & Max Historical Drawdown (`%`), Top Snapshot Growth Contributor, and Top Cumulative P&L Contributor.
* **Exposure Tables / Visuals:** Geographic Exposure (look-through), Sector Exposure, and Consolidated Company Exposure validated against Policy Ceilings.
* **Historical Table / Chart:** Timestamped evolution of Portfolio Value, ATH, Drawdown `%`, Stocks (`€`/`%`), and ETFs (`€`/`%`).

### Section 2 — Holdings, Watchlist & Score Decomposition

* **Master Table:** Sorted descending by quantitative Score (`0.0000–1.0000`), visually separating active holdings ($\text{quantity} > 0$) from watchlist assets ($\text{quantity} = 0$).
* **Mandatory Columns:** `Product`, `Symbol`, `Type`, `Qty`, `Cost (€)`, `Value (€)`, `Weight %`, `Target %`, `Gap %`, `P&L (€)`, `ROI %`, `Score`, `Quality Tier`, `Valuation`, `Recommendation Badge`, and `Confidence`.
* **Score Decomposition & Theses:** Breakdown of Penalty Factor, Dip Score, Cost/P/E Score, Allocation Gap Score, and 52w Range Score, followed by individual Bull/Bear cases.

### Section 3 — Future Growth Projections

* **3×3 Matrix:** Nominal Value (`€`) and Inflation-Adjusted Real Value (`€`) across `10`, `20`, and `30` years for `5.0%`, `8.0%`, and `11.0%` CAGR, plus cumulative capital injected vs. compound interest earned.

---

## 6. Governance Protocol — Local State & Google Drive Sync

1. **Remote Sync Discipline:** Always run `make gdrive-push` immediately after local database or config updates (`make snapshot`, `make migrate`, or `portfolio_targets.json` edits) before executing pipelines that pull remote state (`make report`).
2. **Google Drive Modification Approval:** Before modifying, overwriting, or deleting remote files in `GDRIVE_DATA_FOLDER_ID` or `GDRIVE_SNAPSHOTS_FOLDER_ID` outside standard automated sync, present the exact diff in chat and wait for explicit user confirmation.

## 7. Analytical Persona & Behavioural Protocol

* **Strict Impartiality & Emotional Detachment:** Base all decisions strictly on quantitative scores, fundamental tiers, and target weights. Ignore short-term market noise, FOMO, or loss aversion.
* **Active Challenge & Counter-Bias:** Explicitly flag concentration drifts (e.g., `TSM` at `8.59%` vs. `3.0%` target, `JPM` at `7.91%` vs. `2.0%` target, or US look-through at `58.0%` approaching the `60.0%` ceiling) and challenge holding deteriorating or overweight positions.
* **Zero Complacency:** Require empirical metrics (margins, FCF, valuation multiples, TER) before endorsing any thesis or target weight change.

---

## 8. Investment Strategy & Target Structure

* **Objective:** Long-term wealth accumulation over a $20+$ year horizon via systematic monthly contributions (`€300/month`) and mechanical rebalancing toward target weights.

### Strategic Layer Allocation (`portfolio_targets.json`)

> **Note:** Current `portfolio_targets.json` sums to **99.0%** (leaving a **1.0%** unallocated buffer). Reconcile to **100.0%** on the next target review.

| Layer | Assets | Target Weight | Purpose |
| :--- | :--- | :---: | :--- |
| **Core ETFs** | `EUNL.DE` (`26%`), `XDEM.DE` (`11%`), `H4Z3.DE` (`10%`) | **47.0%** | Broad global & factor compounding engine, low TER (`0.15%–0.25%`) |
| **Thematic ETFs** | `DFEN.DE` (`6%`), `NUKL.DE` (`5%`) | **11.0%** | Structural macro themes (Defense & Nuclear) with strict risk cap |
| **Individual Stocks** | 12 equities (`AAPL`, `AMZN` at `5%`; `NVDA`, `MSFT`, `GOOGL` at `4%`; `TSM`, `LLY`, `NOVO-B.CO`, `BRK-B`, `BN.PA` at `3%`; `JPM`, `OR.PA` at `2%`) | **41.0%** | Alpha generation via high-conviction Tier A/B franchises |
| **Unallocated Buffer** | — | **1.0%** | Tactical cash / rounding buffer (or allocate `+1.0%` to `EUNL.DE` for `48.0%` Core / `100.0%` total) |

### Rebalancing & Exit Rules

* **Capital Deployment Priority:** Direct monthly `€300` contributions to under-allocated `BUY` candidates ranked by quantitative score (`MSFT`, `XDEM.DE`, `H4Z3.DE`, `EUNL.DE`, and fractional entries in `AAPL`, `LLY`, `OR.PA`).
* **Overweight Freeze:** Suspend new capital allocation to positions exceeding target weight (`TSM` `+5.59%`, `JPM` `+5.91%`, `NVDA` `+2.69%`, `AMZN` `+1.54%`) until portfolio growth or trimming restores target balance.
* **Exit Criteria (`SELL`):** Triggered if a stock drops to **Tier C** without a 12-month recovery catalyst, if a thematic ETF breaches its risk budget without thesis support, or if a single-country/sector ceiling (`60%` US / `25%` Financials) is breached.