"""Unit tests for the report-driven portfolio decision report generator."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
from scripts.generate_portfolio_report import (
    REQUIRED_REPORTS,
    _generate_deterministic_fallback_report,
    load_prerequisite_reports,
    main,
    parse_markdown_table,
)


def _write_sample_reports(reports_dir: Path) -> None:
    """Writes minimal valid prerequisite report files into reports_dir."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    for name in REQUIRED_REPORTS:
        (reports_dir / name).write_text(f"# {name}\n\nSample content", encoding="utf-8")


def test_load_prerequisite_reports_success(tmp_path: Path) -> None:
    """Verifies all required prerequisite reports are loaded when present and non-empty."""
    _write_sample_reports(tmp_path)

    loaded: dict[str, str] = load_prerequisite_reports(tmp_path)
    assert set(loaded.keys()) == set(REQUIRED_REPORTS)
    for content in loaded.values():
        assert "Sample content" in content


@pytest.mark.parametrize("missing_report", list(REQUIRED_REPORTS))
def test_load_prerequisite_reports_missing_raises(tmp_path: Path, missing_report: str) -> None:
    """Verifies RuntimeError is raised if any required prerequisite report is missing."""
    _write_sample_reports(tmp_path)
    (tmp_path / missing_report).unlink()

    with pytest.raises(RuntimeError, match="missing or empty"):
        load_prerequisite_reports(tmp_path)


def test_load_prerequisite_reports_empty_raises(tmp_path: Path) -> None:
    """Verifies RuntimeError is raised if a required prerequisite report is empty."""
    _write_sample_reports(tmp_path)
    (tmp_path / REQUIRED_REPORTS[0]).write_text("", encoding="utf-8")

    with pytest.raises(RuntimeError, match="missing or empty"):
        load_prerequisite_reports(tmp_path)


def test_parse_markdown_table() -> None:
    """Verifies markdown table parsing into row dictionaries."""
    table_text = (
        "| Asset | Symbol | Price |\n"
        "|:---|:---:|---:|\n"
        "| Apple | AAPL | €200.00 |\n"
        "| Nvidia | NVDA | €120.00 |\n"
    )
    rows: list[dict[str, str]] = parse_markdown_table(table_text)
    assert len(rows) == 2
    assert rows[0]["Asset"] == "Apple"
    assert rows[0]["Symbol"] == "AAPL"
    assert rows[0]["Price"] == "€200.00"
    assert rows[1]["Symbol"] == "NVDA"


def test_generate_deterministic_fallback_report() -> None:
    """Verifies deterministic Markdown and HTML report generation from prerequisite reports."""
    reports_mock: dict[str, str] = {
        "analysis_report.md": (
            "# Opportunity Report\n\n"
            "**Snapshot Date:** 2026-11-28\n\n"
            "## 1. Executive Macro Summary & Portfolio KPIs\n\n| KPI | Val |\n|---|---|\n| Market Value | €3,300 |\n\n"
            "## 2. Exposure & Concentration Limits\n\n| Sector | % |\n|---|---|\n| Tech | 46.4% |\n\n"
            "## 3. Opportunity Ranking & Rebalance Recommendations\n\n"
            "| Rank | Asset Name | Symbol | Type | Current % | Target % | Score | Recommendation | Confidence |\n"
            "|---|---|---|---|---|---|---|---|---|\n"
            "| #1 | Microsoft | MSFT | STOCK | 0.0% | 4.0% | 0.65 | BUY | 100% |\n\n"
            "## 5. Decision Rationale & Rebalance Findings\n\n- MSFT Thesis\n"
        ),
        "dashboard_report.md": (
            "## 2. Asset Performance & Valuation Summary\n\n"
            "| Asset Name | Symbol / ISIN | Quantity | Market Value | Cost Basis | Unrealized P&L (€) | ROI (%) |\n"
            "|---|---|---|---|---|---|---|\n"
            "| Microsoft | `MSFT` | 0.0 | €0.00 | €0.00 | €0.00 | 0.00% |\n"
        ),
        "quality_report.md": (
            "## 2. Asset Quality Overview\n\n"
            "| Asset Name | Symbol / ISIN | Quality Tier | Valuation / Key Metric |\n"
            "|---|---|---|---|\n"
            "| Microsoft | `MSFT` | Tier A | Fair Value |\n"
        ),
        "projections_report.md": (
            "## 1. Executive Summary & Compound Growth Matrix (3x3)\n\n"
            "| Horizon | Real |\n|---|---|\n| 10y | €50,000 |\n"
        ),
    }
    res_md: str = _generate_deterministic_fallback_report(reports_mock, mode="md")
    assert "## Section 1 — Macro Summary & Historical Evolution" in res_md
    assert "## Section 2 — Holdings Table & Recommendations" in res_md
    assert "## Section 3 — Future Growth Projections (Horizon Matrix)" in res_md
    assert "MSFT" in res_md

    res_html: str = _generate_deterministic_fallback_report(reports_mock, mode="html")
    assert "<!DOCTYPE html>" in res_html
    assert "Portfolio Decision Report" in res_html


def test_main_writes_decision_report_without_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifies main() writes decision_report.md via deterministic fallback when no API key is set."""
    _write_sample_reports(tmp_path)
    monkeypatch.setattr("scripts.generate_portfolio_report.REPORTS_DIR", tmp_path)
    monkeypatch.setattr("sys.argv", ["generate_portfolio_report.py", "md"])

    with patch("scripts.generate_portfolio_report.get_settings") as mock_settings:
        mock_settings.return_value.gemini_api_key = None
        main()

    output_file: Path = tmp_path / "decision_report.md"
    assert output_file.is_file()
    assert "Portfolio Decision & Performance Report" in output_file.read_text(encoding="utf-8")


def test_deterministic_fallback_html_escapes_markup() -> None:
    """Verify HTML fallback escapes raw angle brackets to prevent markup injection."""
    reports_mock: dict[str, str] = {
        "analysis_report.md": (
            "**Snapshot Date:** 2026-12-26\n\n"
            "## 1. Executive Macro Summary & Portfolio KPIs\n\n<script>alert(1)</script>\n"
        ),
        "dashboard_report.md": "",
        "quality_report.md": "",
        "projections_report.md": "",
    }
    res_html: str = _generate_deterministic_fallback_report(reports_mock, mode="html")
    assert "<script>alert(1)</script>" not in res_html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in res_html
