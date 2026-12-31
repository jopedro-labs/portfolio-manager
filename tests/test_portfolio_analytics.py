"""Unit tests for the portfolio analytics engine and dashboard metrics."""

from __future__ import annotations

import pytest
from core.models import Asset, DashboardOverview
from core.portfolio_analytics import PortfolioAnalyticsEngine
from infra.database.finance_sql_extraction import (
    AssetHistoricalRecord,
    PortfolioHistoricalRecord,
)


def test_build_dashboard_overview_snapshot_delta_and_underwater_pnl() -> None:
    """Verifies that snapshot-to-snapshot delta and all-underwater P&L are handled explicitly."""
    engine: PortfolioAnalyticsEngine = PortfolioAnalyticsEngine()

    portfolio_records: list[PortfolioHistoricalRecord] = [
        PortfolioHistoricalRecord(
            snapshot_date="2026-11-19T13:51:08Z",
            total_value_eur=3361.35,
            total_invested_eur=3812.44,
            unrealized_pnl_eur=-451.09,
            unrealized_pnl_pct=-11.83,
        ),
        PortfolioHistoricalRecord(
            snapshot_date="2026-11-27T14:38:14Z",
            total_value_eur=3308.69,
            total_invested_eur=3812.44,
            unrealized_pnl_eur=-503.75,
            unrealized_pnl_pct=-13.21,
        ),
    ]

    asset_records: list[AssetHistoricalRecord] = [
        AssetHistoricalRecord(
            snapshot_date="2026-11-19T13:51:08Z",
            asset_ticker="DFEN.DE",
            asset_name="VanEck Defense UCITS ETF",
            asset_type="ETF",
            quantity=4.0,
            native_price=48.48,
            native_currency="EUR",
            value_eur=193.92,
            invested_eur=203.24,
        ),
        AssetHistoricalRecord(
            snapshot_date="2026-11-19T13:51:08Z",
            asset_ticker="EUNL.DE",
            asset_name="Core MSCI World",
            asset_type="ETF",
            quantity=7.0,
            native_price=128.54,
            native_currency="EUR",
            value_eur=899.78,
            invested_eur=916.97,
        ),
        AssetHistoricalRecord(
            snapshot_date="2026-11-27T14:38:14Z",
            asset_ticker="DFEN.DE",
            asset_name="VanEck Defense UCITS ETF",
            asset_type="ETF",
            quantity=4.0,
            native_price=49.575,
            native_currency="EUR",
            value_eur=198.30,
            invested_eur=203.24,
        ),
        AssetHistoricalRecord(
            snapshot_date="2026-11-27T14:38:14Z",
            asset_ticker="EUNL.DE",
            asset_name="Core MSCI World",
            asset_type="ETF",
            quantity=7.0,
            native_price=126.495,
            native_currency="EUR",
            value_eur=885.47,
            invested_eur=916.97,
        ),
    ]

    current_assets: list[Asset] = [
        Asset(
            name="VanEck Defense UCITS ETF",
            yahoo_ticker="DFEN.DE",
            isin="IE000YYE6WK5",
            asset_type="ETF",
            quantity=4.0,
            average_buy_price=50.81,
        ),
        Asset(
            name="Core MSCI World",
            yahoo_ticker="EUNL.DE",
            isin="IE00B4L5Y983",
            asset_type="ETF",
            quantity=7.0,
            average_buy_price=131.00,
        ),
    ]

    overview: DashboardOverview = engine.build_dashboard_overview(
        asset_records=asset_records,
        portfolio_records=portfolio_records,
        current_assets=current_assets,
    )

    assert overview.top_growth_contributor is not None
    assert "DFEN.DE" in overview.top_growth_contributor
    assert "+€4.38" in overview.top_growth_contributor
    assert "2026-11-19" in overview.top_growth_contributor

    assert overview.top_pnl_contributor is not None
    assert "None (All positions underwater" in overview.top_pnl_contributor
    assert "DFEN.DE" in overview.top_pnl_contributor
    assert "€-4.94" in overview.top_pnl_contributor


def test_build_dashboard_overview_all_contracted() -> None:
    """Verifies that when all assets decline in value between snapshots, it is reported explicitly."""
    engine: PortfolioAnalyticsEngine = PortfolioAnalyticsEngine()

    portfolio_records: list[PortfolioHistoricalRecord] = [
        PortfolioHistoricalRecord(
            snapshot_date="2026-11-19T13:51:08Z",
            total_value_eur=1000.0,
            total_invested_eur=900.0,
            unrealized_pnl_eur=100.0,
            unrealized_pnl_pct=11.11,
        ),
        PortfolioHistoricalRecord(
            snapshot_date="2026-11-27T14:38:14Z",
            total_value_eur=900.0,
            total_invested_eur=900.0,
            unrealized_pnl_eur=0.0,
            unrealized_pnl_pct=0.0,
        ),
    ]

    asset_records: list[AssetHistoricalRecord] = [
        AssetHistoricalRecord(
            snapshot_date="2026-11-19T13:51:08Z",
            asset_ticker="ABC",
            asset_name="Asset ABC",
            asset_type="STOCK",
            quantity=10.0,
            native_price=100.0,
            native_currency="EUR",
            value_eur=1000.0,
            invested_eur=900.0,
        ),
        AssetHistoricalRecord(
            snapshot_date="2026-11-27T14:38:14Z",
            asset_ticker="ABC",
            asset_name="Asset ABC",
            asset_type="STOCK",
            quantity=10.0,
            native_price=90.0,
            native_currency="EUR",
            value_eur=900.0,
            invested_eur=900.0,
        ),
    ]

    overview: DashboardOverview = engine.build_dashboard_overview(
        asset_records=asset_records,
        portfolio_records=portfolio_records,
    )

    assert overview.top_growth_contributor == "None (All assets contracted in period)"


def test_build_dashboard_overview_empty_snapshots() -> None:
    """Verifies empty historical snapshots produce zeroed drawdown without failing."""
    engine: PortfolioAnalyticsEngine = PortfolioAnalyticsEngine()

    overview: DashboardOverview = engine.build_dashboard_overview(
        asset_records=[],
        portfolio_records=[],
        current_assets=[],
    )

    assert overview.max_drawdown_percent == 0.0


def test_build_dashboard_overview_ath_and_max_drawdown() -> None:
    """Verifies max drawdown calculation across multiple historical snapshots."""
    engine: PortfolioAnalyticsEngine = PortfolioAnalyticsEngine()

    portfolio_records: list[PortfolioHistoricalRecord] = [
        PortfolioHistoricalRecord(
            snapshot_date="2026-12-01T10:00:00Z",
            total_value_eur=3336.93,
            total_invested_eur=3547.33,
            unrealized_pnl_eur=-210.40,
            unrealized_pnl_pct=-5.93,
        ),
        PortfolioHistoricalRecord(
            snapshot_date="2026-12-05T10:00:00Z",
            total_value_eur=3208.39,
            total_invested_eur=3547.33,
            unrealized_pnl_eur=-338.94,
            unrealized_pnl_pct=-9.55,
        ),
        PortfolioHistoricalRecord(
            snapshot_date="2026-12-09T10:00:00Z",
            total_value_eur=3280.00,
            total_invested_eur=3547.33,
            unrealized_pnl_eur=-267.33,
            unrealized_pnl_pct=-7.54,
        ),
    ]

    overview: DashboardOverview = engine.build_dashboard_overview(
        asset_records=[],
        portfolio_records=portfolio_records,
    )

    assert overview.max_drawdown_percent == pytest.approx(-3.85, abs=0.02)
