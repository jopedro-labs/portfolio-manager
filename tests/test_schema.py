"""Unit tests for SQLite schema initialization and multi-DB lifecycle."""

from __future__ import annotations

from pathlib import Path

from infra.database.connection import get_db_context
from infra.database.schema import initialize_database


def test_initialize_database_initializes_multiple_distinct_databases(tmp_path: Path) -> None:
    """Verify initialize_database creates tables independently for each distinct DB file."""
    db_one: Path = tmp_path / "first.db"
    db_two: Path = tmp_path / "second.db"

    with get_db_context(db_one) as conn1:
        initialize_database(conn1)
        tables1 = {
            row["name"]
            for row in conn1.execute(
                "SELECT name FROM sqlite_master WHERE type='table';"
            ).fetchall()
        }
        assert "assets" in tables1
        assert "portfolio_snapshots" in tables1

    with get_db_context(db_two) as conn2:
        initialize_database(conn2)
        tables2 = {
            row["name"]
            for row in conn2.execute(
                "SELECT name FROM sqlite_master WHERE type='table';"
            ).fetchall()
        }
        assert "assets" in tables2
        assert "portfolio_snapshots" in tables2
        assert "asset_fundamentals" in tables2
