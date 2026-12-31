"""Generate consolidated portfolio decision reports in HTML or Markdown.

Synthesizes the executive daily portfolio decision report (reports/decision_report.md or .html)
strictly from four prerequisite reports already present in REPORTS_DIR:
- analysis_report.md (Opportunity & Exposure Analysis)
- dashboard_report.md (Dashboard & Historical Performance)
- projections_report.md (Wealth & Compound Growth Projections)
- quality_report.md (Fundamental Quality Evaluations)

Passes the four reports to Gemini AI (guided by rules.md, analyst.md, reporter.md) with a
zero-alteration ground-truth preservation mandate, falling back to a deterministic report
assembly engine if the Gemini API is unavailable.
"""

from __future__ import annotations

import argparse
import html
import re
import sys
from datetime import UTC
from datetime import datetime as dt_cls
from pathlib import Path

# Ensure root directory is in pythonpath
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import AGENTS_DIR, DATA_DIR, REPORTS_DIR, get_settings  # noqa: E402
from core_services.file_utils.file_utils import load_file_content  # noqa: E402
from core_services.logger import logger  # noqa: E402
from google import genai  # noqa: E402
from google.genai import types  # noqa: E402

RULES_FILE: Path = DATA_DIR / "rules.md"
ANALYST_FILE: Path = AGENTS_DIR / "analyst.md"
REPORTER_FILE: Path = AGENTS_DIR / "reporter.md"

REQUIRED_REPORTS: tuple[str, ...] = (
    "analysis_report.md",
    "dashboard_report.md",
    "projections_report.md",
    "quality_report.md",
)


def load_prerequisite_reports(reports_dir: Path) -> dict[str, str]:
    """Loads all required prerequisite markdown reports from REPORTS_DIR.

    Args:
        reports_dir: Directory containing generated reports.

    Returns:
        Dictionary mapping report filename to UTF-8 text content.

    Raises:
        RuntimeError: If any required report is missing or empty.
    """
    loaded_reports: dict[str, str] = {}

    for report_name in REQUIRED_REPORTS:
        report_file = reports_dir / report_name
        if not report_file.is_file() or report_file.stat().st_size == 0:
            raise RuntimeError(
                f"Required prerequisite report '{report_name}' is missing or empty in '{reports_dir}'."
            )
        loaded_reports[report_name] = report_file.read_text(encoding="utf-8")

    return loaded_reports


def parse_markdown_table(text: str) -> list[dict[str, str]]:
    """Parses a markdown table into a list of row dictionaries mapping header to cell text."""
    rows: list[dict[str, str]] = []
    headers: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|") or not line.endswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if all(re.match(r"^:?-+:?$", c) for c in cells):
            continue
        if not headers:
            headers = cells
        else:
            row_dict = {h: (cells[i] if i < len(cells) else "") for i, h in enumerate(headers)}
            rows.append(row_dict)
    return rows


def _extract_markdown_section(
    content: str, start_header: str, end_header: str | None = None
) -> str:
    """Extracts a section from markdown content by header boundaries."""
    pattern = rf"(?:^|\n)({re.escape(start_header)}\n.*?)"
    if end_header:
        pattern += rf"(?=\n{re.escape(end_header)}|\Z)"
    else:
        pattern += r"(?=\n## |\Z)"
    match = re.search(pattern, content, re.S)
    return match.group(1).strip() if match else ""


def _strip_formatting(value: str) -> str:
    """Removes backticks and bold markdown asterisks from a symbol or metric string."""
    return re.sub(r"[`*]", "", value).strip()


def _generate_deterministic_fallback_report(
    reports_content: dict[str, str], mode: str = "md"
) -> str:
    """Builds the consolidated decision report deterministically from prerequisite reports."""
    analysis_md = reports_content.get("analysis_report.md", "")
    dashboard_md = reports_content.get("dashboard_report.md", "")
    quality_md = reports_content.get("quality_report.md", "")
    projections_md = reports_content.get("projections_report.md", "")

    date_match = re.search(r"\*\*Snapshot Date:\*\*\s*([^\s\n]+)", analysis_md)
    snapshot_date = (
        date_match.group(1).strip() if date_match else dt_cls.now(UTC).strftime("%Y-%m-%d")
    )

    dash_perf_sec = re.search(
        r"## 2\. Asset Performance & Valuation Summary\n\n(.*?)(?=\n---|\Z)",
        dashboard_md,
        re.S,
    )
    dash_rows = parse_markdown_table(dash_perf_sec.group(1)) if dash_perf_sec else []
    dash_by_sym = {_strip_formatting(r.get("Symbol / ISIN", "")): r for r in dash_rows}

    qual_sec = re.search(
        r"## 2\. Asset Quality Overview\n\n(.*?)(?=\n---|\Z)",
        quality_md,
        re.S,
    )
    qual_rows = parse_markdown_table(qual_sec.group(1)) if qual_sec else []
    qual_by_sym = {_strip_formatting(r.get("Symbol / ISIN", "")): r for r in qual_rows}

    opp_sec = re.search(
        r"## 3\. Opportunity Ranking & Rebalance Recommendations\n\n(.*?)(?=\n---|\Z)",
        analysis_md,
        re.S,
    )
    opp_rows = parse_markdown_table(opp_sec.group(1)) if opp_sec else []

    kpi_block = _extract_markdown_section(
        analysis_md, "## 1. Executive Macro Summary & Portfolio KPIs"
    )
    exposure_block = _extract_markdown_section(analysis_md, "## 2. Exposure & Concentration Limits")
    history_block = _extract_markdown_section(
        dashboard_md, "## 4. Portfolio Historical Evolution & Drawdown Track"
    )
    theses_block = _extract_markdown_section(
        analysis_md, "## 5. Decision Rationale & Rebalance Findings"
    )
    projections_matrix_block = _extract_markdown_section(
        projections_md, "## 1. Executive Summary & Compound Growth Matrix (3x3)"
    )
    projections_detail_block = _extract_markdown_section(
        projections_md, "## 2. Detailed Breakdown by Scenario"
    )

    md_lines: list[str] = [
        f"# Portfolio Decision & Performance Report — {snapshot_date}",
        "",
        f"> **Generated at:** {dt_cls.now(UTC).strftime('%Y-%m-%d %H:%M:%S UTC')}  ",
        "> **Governance & Framework:** Deterministic Engine Active (`rules.md` v2.4)  ",
        "> **Input Sources:** `analysis_report.md`, `dashboard_report.md`, `projections_report.md`, `quality_report.md`",
        "",
        "---",
        "",
        "## Section 1 — Macro Summary & Historical Evolution",
        "",
    ]

    if kpi_block:
        md_lines.append(
            kpi_block.replace(
                "## 1. Executive Macro Summary & Portfolio KPIs", "### Core Portfolio KPIs"
            )
        )
        md_lines.append("")

    if exposure_block:
        md_lines.append(
            exposure_block.replace(
                "## 2. Exposure & Concentration Limits",
                "### Look-Through Exposure & Concentration Limits",
            )
        )
        md_lines.append("")

    if history_block:
        md_lines.append(
            history_block.replace(
                "## 4. Portfolio Historical Evolution & Drawdown Track",
                "### Portfolio Historical Trajectory & Drawdown Tracking",
            )
        )
        md_lines.append("")

    md_lines.extend(
        [
            "---",
            "",
            "## Section 2 — Holdings Table & Recommendations",
            "",
            "### Consolidated Active Holdings & Watchlist Decision Matrix",
            "",
            "| Product | Symbol | Type | Qty | Cost Basis | Market Value | Current % | Target % | P&L | Score | Quality Tier | Valuation | Recommendation | Confidence |",
            "|:---|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|",
        ]
    )

    for r in opp_rows:
        sym = _strip_formatting(r.get("Symbol", ""))
        dash_item = dash_by_sym.get(sym, {})
        qual_item = qual_by_sym.get(sym, {})

        name = r.get("Asset Name", "-")
        atype = r.get("Type", "-")
        qty = dash_item.get("Quantity", "0.0")
        cost = dash_item.get("Cost Basis", "€0.00")
        val = dash_item.get("Market Value", "€0.00")
        current_pct = r.get("Current %", "0.0%")
        target_pct = r.get("Target %", "0.0%")

        pnl_val = dash_item.get("Unrealized P&L (€)")
        roi_val = dash_item.get("ROI (%)")
        pnl_str = f"{pnl_val} ({roi_val})" if pnl_val and roi_val else "—"

        score = r.get("Score", "0.0")
        tier = qual_item.get("Quality Tier", "Tier B")
        valuation = qual_item.get("Valuation / Key Metric", "Fair Value")
        rec = r.get("Recommendation", "HOLD")
        conf = r.get("Confidence", "High (4/5 · 80%)")

        md_lines.append(
            f"| {name} | `{sym}` | {atype} | {qty} | {cost} | {val} | {current_pct} | {target_pct} | "
            f"{pnl_str} | {score} | {tier} | {valuation} | {rec} | {conf} |"
        )

    md_lines.append("")

    if theses_block:
        md_lines.append(
            theses_block.replace(
                "## 5. Decision Rationale & Rebalance Findings",
                "### Fundamental Theses & Decision Rationale",
            )
        )
        md_lines.append("")

    md_lines.extend(
        [
            "---",
            "",
            "## Section 3 — Future Growth Projections (Horizon Matrix)",
            "",
        ]
    )

    if projections_matrix_block:
        md_lines.append(
            projections_matrix_block.replace(
                "## 1. Executive Summary & Compound Growth Matrix (3x3)",
                "### 3x3 Long-Term Compounding Matrix",
            )
        )
        md_lines.append("")

    if projections_detail_block:
        md_lines.append(
            projections_detail_block.replace(
                "## 2. Detailed Breakdown by Scenario",
                "### Detailed Compounding Milestones by Scenario",
            )
        )
        md_lines.append("")

    markdown_result = "\n".join(md_lines)

    if mode == "html":
        return (
            "<!DOCTYPE html>\n"
            '<html lang="en">\n'
            "<head>\n"
            '  <meta charset="UTF-8">\n'
            "  <title>Portfolio Decision Report</title>\n"
            "  <style>\n"
            "    body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; line-height: 1.6; max-width: 1200px; margin: 40px auto; padding: 0 20px; color: #24292e; background-color: #fafbfc; }\n"
            "    table { border-collapse: collapse; width: 100%; margin: 20px 0; background-color: #ffffff; }\n"
            "    th, td { border: 1px solid #e1e4e8; padding: 10px 12px; text-align: left; }\n"
            "    th { background-color: #f6f8fa; font-weight: 600; }\n"
            "    tr:nth-child(even) { background-color: #fcfcfc; }\n"
            "    code { font-family: SFMono-Regular, Consolas, 'Liberation Mono', Menlo, monospace; background-color: #f6f8fa; padding: 2px 4px; border-radius: 3px; font-size: 85%; }\n"
            "    hr { border: 0; border-top: 1px solid #e1e4e8; margin: 30px 0; }\n"
            "    pre { background: #f6f8fa; padding: 16px; border-radius: 6px; overflow: auto; }\n"
            "  </style>\n"
            "</head>\n"
            "<body>\n"
            '<pre style="white-space: pre-wrap; font-family: inherit;">'
            f"{html.escape(markdown_result)}</pre>\n"
            "</body>\n"
            "</html>"
        )

    return markdown_result


def main() -> None:
    """Execute the report synthesis pipeline from prerequisite reports."""
    parser = argparse.ArgumentParser(
        description="Generate consolidated portfolio decision report in Markdown or HTML."
    )
    parser.add_argument(
        "mode",
        nargs="?",
        default="md",
        choices=["md", "html", "-md", "-html"],
        help="Report format: 'md' or 'html' (defaults to 'md').",
    )
    args = parser.parse_args()

    raw_mode: str = args.mode.lstrip("-").lower()
    mode: str = "html" if raw_mode == "html" else "md"

    settings = get_settings()
    logger.section(f"[generate report] Generating Portfolio Decision Report ({mode.upper()})")

    reports_content = load_prerequisite_reports(REPORTS_DIR)

    output_filename: str = "decision_report.html" if mode == "html" else "decision_report.md"
    output_path: Path = REPORTS_DIR / output_filename
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)

    today_str: str = dt_cls.now(UTC).strftime("%Y-%m-%d")
    api_key = settings.gemini_api_key
    report_content: str | None = None

    if api_key:
        try:
            logger.info(
                "[generate report] Invoking Gemini AI model for narrative decision report generation..."
            )
            rules_content: str = load_file_content(RULES_FILE)
            analyst_content: str = load_file_content(ANALYST_FILE)
            reporter_content: str = load_file_content(REPORTER_FILE)

            system_instruction: str = (
                f"{rules_content}\n\n"
                f"--- ANALYST ROLE ---\n{analyst_content}\n\n"
                f"--- REPORTER ROLE ---\n{reporter_content}\n\n"
                "CRITICAL MANDATE — STRICT GROUND TRUTH PRESERVATION:\n"
                "All quantitative scores, quality tiers, valuation statuses, recommendations, "
                "look-through exposure percentages, and compounding projections are provided in the four prerequisite reports below. "
                "You MUST preserve 100% of all metrics, scores, quality tiers, valuation statuses, exposure percentages, "
                "and recommendations from the source reports without altering, recalculating, or inventing any figures.\n"
                "Do NOT introduce speculative numbers or diverge from the provided tables.\n"
                "TOTAL ACCOUNT EQUITY MANDATE: The description or breakdown for "
                "'Total Account Equity (XTB)' MUST strictly be "
                "'Invested Portfolio Value + Uninvested Cash (Free Funds)' and must NEVER "
                "refer to invested capital / cost basis.\n"
                "CONFIDENCE INDICATOR MANDATE: Preserve the canonical confidence format from analysis_report.md "
                "(e.g. 'High (5/5 · 100%)', 'High (4/5 · 80%)', 'Medium-High (3.5/5 · 70%)', 'Medium (3/5 · 60%)')."
            )

            prompt = (
                f"Generate a daily consolidated portfolio decision report in {mode.upper()} format.\n\n"
                f"Today's date is {today_str}. Canonical output file is decision_report.{mode}.\n\n"
                f"The consolidated report must strictly adhere to the mandatory 3-section format from rules.md:\n"
                "- Section 1: Macro Summary & Historical Evolution (KPIs, Cash/Equity, Sector & Geographic Exposure, ATH/Drawdown trajectory)\n"
                "- Section 2: Holdings Table & Recommendations (Active holdings + Watchlist qty=0, Quality Tiers, Valuations, Scores, Recommendations, Theses/Rationale)\n"
                "- Section 3: Future Growth Projections (3x3 scenario matrix with nominal and inflation-adjusted real values)\n\n"
                "--- PREREQUISITE GROUND-TRUTH REPORTS ---\n\n"
                f"### 1. OPPORTUNITY & EXPOSURE ANALYSIS (analysis_report.md)\n{reports_content['analysis_report.md']}\n\n"
                f"### 2. DASHBOARD & HISTORICAL PERFORMANCE (dashboard_report.md)\n{reports_content['dashboard_report.md']}\n\n"
                f"### 3. WEALTH & COMPOUND PROJECTIONS (projections_report.md)\n{reports_content['projections_report.md']}\n\n"
                f"### 4. FUNDAMENTAL QUALITY EVALUATIONS (quality_report.md)\n{reports_content['quality_report.md']}\n\n"
                "Synthesize these four reports into a unified, coherent executive decision report."
            )

            client = genai.Client(api_key=api_key)
            response = client.models.generate_content(
                model=settings.gemini_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system_instruction,
                ),
            )
            report_content = response.text
            logger.success(
                "[generate report] Successfully received narrative report from Gemini AI."
            )
        except Exception as e:
            logger.warning(
                f"[generate report] Gemini API call failed or quota exceeded ({e}). "
                "Failing over to deterministic local report generation..."
            )
            report_content = None

    if not report_content:
        logger.info(
            "[generate report] Using deterministic fallback engine for report generation..."
        )
        report_content = _generate_deterministic_fallback_report(reports_content, mode=mode)

    output_path.write_text(report_content, encoding="utf-8")
    logger.success(f"[generate report] Report successfully written to '{output_path}'.")


if __name__ == "__main__":
    main()
