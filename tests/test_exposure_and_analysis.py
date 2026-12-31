"""Regression tests for stock quality normalization, exposure penalties, and repositories."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from core.analysis import evaluate_stock_quality
from core.exposure import ExposureEngine
from core.models import (
    Asset,
    PortfolioSnapshot,
    RebalanceRecommendation,
    RecommendationAction,
    ScoredAsset,
    StockDetails,
    UrgencyLevel,
)
from core.repositories import (
    SqliteHistoryRepository,
    SqliteOpportunityRepository,
    SqlitePortfolioRepository,
)
from infra.database.connection import get_db_context
from infra.database.schema import initialize_database


def test_evaluate_stock_quality_normalizes_ratio_debt_to_equity_consistently() -> None:
    """Verify ratio-scale D/E (7.5 == 750%) triggers Tier C knockout and elevated leverage risk."""
    details = StockDetails(
        profit_margins_pct=25.0,
        revenue_growth_pct=12.0,
        earnings_growth_pct=15.0,
        total_debt_to_equity=7.5,
        pe_ratio=20.0,
    )
    res = evaluate_stock_quality(details)
    assert res["tier"] == "Tier C"
    assert any("Elevated debt-to-equity" in b and "750.0%" in b for b in res["bear_case"])


def test_exposure_penalty_factor_normalizes_sector_and_country_aliases() -> None:
    """Verify calculate_penalty_factor normalizes sector/country aliases before lookup."""
    engine = ExposureEngine()
    sector_pcts = {"Technology": 50.0}
    country_pcts = {"United States": 75.0}

    penalty = engine.calculate_penalty_factor(
        sector="Information Technology",
        country="USA",
        sector_percentages=sector_pcts,
        country_percentages=country_pcts,
    )
    assert penalty < 1.0


def test_save_opportunity_report_accepts_scored_asset_directly(tmp_path: Path) -> None:
    """Verify SqliteOpportunityRepository.save_opportunity_report accepts ScoredAsset instances."""
    db_path: Path = tmp_path / "opp.db"
    repo = SqliteOpportunityRepository(db_path=db_path)

    rec = RebalanceRecommendation(
        action=RecommendationAction.BUY,
        confidence_score=0.80,
        reasoning="Under target weight.",
        target_allocation_pct=10.0,
        urgency_level=UrgencyLevel.MEDIUM,
        risk_score=2,
        valuation_score=7,
    )
    scored = ScoredAsset(
        symbol="AAPL",
        name="Apple Inc.",
        asset_type="STOCK",
        raw_score=0.75,
        penalty_factor=1.0,
        final_score=0.75,
        quality_tier="Tier A",
        valuation_status="Fair Value",
        recommendation=rec,
        dip_score=0.5,
        cost_or_pe_score=0.8,
        allocation_score=0.9,
        range_score=0.7,
    )

    repo.save_opportunity_report(
        timestamp="2026-12-26 20:00:00",
        total_value_eur=1000.0,
        has_ai=False,
        ranked_scores=[scored],
        asset_dict_map={"AAPL": {"current_price": 200.0, "current_allocation_pct": 5.0}},
        recommendations_map={"AAPL": rec},
        total_invested_eur=900.0,
    )

    top = repo.load_latest_top_opportunities(limit=5)
    assert len(top) == 1
    assert top[0]["symbol"] == "AAPL"
    assert top[0]["quant_score"] == 0.75


def test_get_asset_fundamentals_converts_timezone_aware_timestamps(tmp_path: Path) -> None:
    """Verify non-UTC offset timestamps are converted to UTC rather than overwritten."""
    db_path: Path = tmp_path / "tz.db"
    portfolio_repo = SqlitePortfolioRepository(db_path)
    portfolio_repo.save_assets(
        [
            Asset(
                name="Apple Inc.",
                isin="US0378331005",
                yahoo_ticker="AAPL",
                quantity=1.0,
                average_buy_price=150.0,
                asset_type="STOCK",
            )
        ]
    )

    # 30 minutes ago expressed in UTC-05:00 — must be treated as fresh within 1-hour TTL
    tz_minus_5 = timezone(timedelta(hours=-5))
    fetched_local = (datetime.now(UTC) - timedelta(minutes=30)).astimezone(tz_minus_5)

    with get_db_context(db_path) as conn:
        initialize_database(conn)
        asset_id = int(
            conn.execute("SELECT id FROM assets WHERE isin = 'US0378331005'").fetchone()["id"]
        )
        conn.execute(
            """
            INSERT INTO asset_fundamentals (asset_id, asset_type, fetched_at, details_json)
            VALUES (?, 'STOCK', ?, '{"pe_ratio": 25.0}')
            """,
            (asset_id, fetched_local.isoformat()),
        )

    opp_repo = SqliteOpportunityRepository(db_path)
    cached = opp_repo.get_asset_fundamentals(asset_id=asset_id, asset_type="STOCK", ttl_hours=1)
    assert isinstance(cached, StockDetails)
    assert cached.pe_ratio == 25.0


def test_sqlite_history_repository_parses_iso_t_timestamp_date(tmp_path: Path) -> None:
    """Verify SqliteHistoryRepository.load_history extracts YYYY-MM-DD from ISO T timestamps."""
    db_path: Path = tmp_path / "hist.db"
    hist_repo = SqliteHistoryRepository(db_path)
    snap = PortfolioSnapshot(
        date="2026-12-26",
        timestamp="2026-12-26T21:00:00Z",
        total_invested_eur=1000.0,
        total_market_value_eur=1100.0,
        unrealized_pnl_eur=100.0,
        unrealized_pnl_pct=10.0,
        holdings=[],
    )
    hist_repo.save_snapshot(snap)
    loaded = hist_repo.load_history()
    assert len(loaded) == 1
    assert loaded[0].date == "2026-12-26"


def test_stock_provider_parse_float_filters_near_zero_debt_to_equity() -> None:
    """Verify StockProvider._parse_float treats near-zero debtToEquity as missing."""
    from core.data_collectors import StockProvider

    assert StockProvider._parse_float({"debtToEquity": 0.005}, "debtToEquity") is None
    assert StockProvider._parse_float({"debtToEquity": 45.2}, "debtToEquity") == 45.2
