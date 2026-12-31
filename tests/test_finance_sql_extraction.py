from __future__ import annotations

import sqlite3
from pathlib import Path

from infra.database.connection import get_db_context
from infra.database.finance_sql_extraction import AssetHistoricalRecord, FinanceSQLExtractor
from infra.database.schema import initialize_database


def _create_test_db(db_path: Path) -> None:
    """Initialise schema and seed snapshots with different asset counts."""
    with get_db_context(db_path) as conn:
        initialize_database(conn)
        cursor: sqlite3.Cursor = conn.cursor()

        # Current active assets (3 assets with quantity > 0): EUNL.DE, TSM, H4Z3.DE
        cursor.executemany(
            """
            INSERT INTO assets (id, yahoo_ticker, name, asset_type, quantity, average_buy_price)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (1, "EUNL.DE", "Core MSCI World", "ETF", 7.0, 130.0),
                (2, "TSM", "Taiwan Semiconductor", "STOCK", 1.0, 388.0),
                (3, "H4Z3.DE", "HSBC MSCI EM", "ETF", 24.0, 14.0),
            ],
        )

        # Snapshot 1 (older, only 2 asset entries) and Snapshot 2 (newer, all 3 entries)
        cursor.executemany(
            """
            INSERT INTO portfolio_snapshots (
                id, timestamp, total_invested_eur, total_market_value_eur,
                unrealized_pnl_eur, unrealized_pnl_pct, is_baseline
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (10, "2026-12-01T10:00:00Z", 500.0, 480.0, -20.0, -4.0, 0),
                (20, "2026-12-09T15:00:00Z", 1600.0, 1550.0, -50.0, -3.125, 0),
                (30, "2026-12-09T16:00:00Z", 1600.0, 0.0, 0.0, 0.0, 0),
            ],
        )

        cursor.executemany(
            """
            INSERT INTO asset_snapshots (
                snapshot_id, asset_id, quantity, value_eur, invested_eur,
                native_price, native_currency
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (10, 1, 3.0, 390.0, 390.0, 130.0, "EUR"),
                (10, 2, 0.25, 90.0, 110.0, 97.0, "USD"),
                (20, 1, 7.0, 900.0, 910.0, 128.57, "EUR"),
                (20, 2, 1.0, 310.0, 388.0, 337.0, "USD"),
                (20, 3, 24.0, 340.0, 336.0, 14.17, "EUR"),
            ],
        )
        conn.commit()


def test_fetch_asset_history_includes_snapshots_with_varying_asset_sets(tmp_path: Path) -> None:
    """Verify snapshots with fewer asset rows than current active assets are retained."""
    db_path: Path = tmp_path / "finances_test.db"
    _create_test_db(db_path)

    extractor: FinanceSQLExtractor = FinanceSQLExtractor(db_path)
    records: list[AssetHistoricalRecord] = extractor.fetch_asset_history()

    assert [(r.snapshot_date, r.asset_ticker) for r in records] == [
        ("2026-12-01T10:00:00Z", "EUNL.DE"),
        ("2026-12-01T10:00:00Z", "TSM"),
        ("2026-12-09T15:00:00Z", "EUNL.DE"),
        ("2026-12-09T15:00:00Z", "H4Z3.DE"),
        ("2026-12-09T15:00:00Z", "TSM"),
    ]
