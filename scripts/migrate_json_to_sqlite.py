"""Script for migrating and reconciling portfolio targets and positions into SQLite.

Uses ``data/portfolio_targets.json`` as the canonical definition of tracked assets
in the ``assets`` table, enriches matching ISINs with ``quantity`` and
``average_buy_price`` from ``data/portfolio.json`` (defaulting to ``0.0`` when
absent), and removes obsolete assets not present in ``portfolio_targets.json``.
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

# Ensure root directory is in pythonpath
ROOT_DIR: Path = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import DATA_DIR, get_settings  # noqa: E402
from core_services.logger import logger  # noqa: E402
from infra.database.connection import get_db_context  # noqa: E402
from infra.database.schema import initialize_database  # noqa: E402

_ALLOWED_DEPENDENT_TABLES: frozenset[str] = frozenset(
    {
        "asset_snapshots",
        "asset_fundamentals",
        "stock_fundamental_history",
        "etf_fundamental_history",
    }
)


def _load_json_object(file_path: Path, label: str, required: bool = True) -> dict[str, Any]:
    """Loads a JSON object from disk with explicit error handling.

    Args:
        file_path: Target path to the JSON file.
        label: Human-readable dataset label used in log messages.
        required: Whether a missing or unreadable file should abort execution.

    Returns:
        Parsed dictionary from JSON, or an empty dictionary when optional and missing.

    Raises:
        SystemExit: If ``required`` is True and the file is missing, unreadable, or invalid.
    """
    if not file_path.exists():
        msg: str = f"[migrate] {label} file not found at '{file_path}'."
        if required:
            logger.error(msg)
            sys.exit(1)
        logger.warning(f"{msg} Defaulting to empty dataset.")
        return {}

    try:
        with open(file_path, encoding="utf-8") as handle:
            raw_data: Any = json.load(handle)
    except (json.JSONDecodeError, OSError) as exc:
        msg = f"[migrate] Failed to read {label} file '{file_path}': {exc}"
        if required:
            logger.error(msg)
            sys.exit(1)
        logger.warning(f"{msg} Defaulting to empty dataset.")
        return {}

    if not isinstance(raw_data, dict):
        msg = f"[migrate] Invalid structure in '{file_path}': expected top-level JSON object."
        if required:
            logger.error(msg)
            sys.exit(1)
        logger.warning(f"{msg} Defaulting to empty dataset.")
        return {}

    return raw_data


def _build_positions_by_isin(portfolio_data: dict[str, Any]) -> dict[str, tuple[float, float]]:
    """Indexes position quantities and average buy prices by normalized ISIN.

    Args:
        portfolio_data: Parsed contents of ``portfolio.json``.

    Returns:
        Mapping of uppercase ISIN to ``(quantity, average_buy_price)``.
    """
    positions: dict[str, tuple[float, float]] = {}
    raw_assets: Any = portfolio_data.get("assets", [])
    if not isinstance(raw_assets, list):
        return positions

    for item in raw_assets:
        if not isinstance(item, dict):
            continue
        raw_isin: Any = item.get("isin")
        if not raw_isin or not str(raw_isin).strip():
            continue
        isin: str = str(raw_isin).strip().upper()
        quantity: float = float(item.get("quantity") or 0.0)
        avg_price: float = float(item.get("average_buy_price") or 0.0)
        positions[isin] = (quantity, avg_price)

    return positions


def _delete_stale_assets(
    cursor: sqlite3.Cursor,
    active_isins: list[str],
) -> int:
    """Deletes assets not present in ``active_isins`` along with dependent rows.

    Uses temporary tables and parameterized queries to keep SQL construction safe
    and static-analysis clean.

    Args:
        cursor: Active database cursor inside an open transaction.
        active_isins: Non-empty list of uppercase ISINs from ``portfolio_targets.json``.

    Returns:
        Number of asset rows removed from ``assets``.
    """
    if not active_isins:
        return 0

    cursor.execute("CREATE TEMP TABLE IF NOT EXISTS _active_isins (isin TEXT PRIMARY KEY);")
    cursor.execute("DELETE FROM _active_isins;")
    cursor.executemany(
        "INSERT OR IGNORE INTO _active_isins (isin) VALUES (?);",
        [(isin,) for isin in active_isins],
    )

    cursor.execute(
        """
        SELECT id, isin, yahoo_ticker
        FROM assets
        WHERE isin IS NULL
           OR isin NOT IN (SELECT isin FROM _active_isins);
        """
    )
    stale_rows: list[sqlite3.Row] = cursor.fetchall()
    if not stale_rows:
        cursor.execute("DROP TABLE IF EXISTS _active_isins;")
        return 0

    stale_ids: list[int] = [int(row["id"]) for row in stale_rows]
    for row in stale_rows:
        logger.info(
            f"[migrate] Removing obsolete asset id={row['id']} "
            f"(isin={row['isin']}, ticker={row['yahoo_ticker']})."
        )

    cursor.execute(
        "CREATE TEMP TABLE IF NOT EXISTS _stale_asset_ids (asset_id INTEGER PRIMARY KEY);"
    )
    cursor.execute("DELETE FROM _stale_asset_ids;")
    cursor.executemany(
        "INSERT OR IGNORE INTO _stale_asset_ids (asset_id) VALUES (?);",
        [(asset_id,) for asset_id in stale_ids],
    )

    for table_name in _ALLOWED_DEPENDENT_TABLES:
        if table_name not in _ALLOWED_DEPENDENT_TABLES:
            continue
        if table_name == "asset_snapshots":
            cursor.execute(
                "DELETE FROM asset_snapshots WHERE asset_id IN (SELECT asset_id FROM _stale_asset_ids);"
            )
        elif table_name == "asset_fundamentals":
            cursor.execute(
                "DELETE FROM asset_fundamentals WHERE asset_id IN (SELECT asset_id FROM _stale_asset_ids);"
            )
        elif table_name == "stock_fundamental_history":
            cursor.execute(
                "DELETE FROM stock_fundamental_history WHERE asset_id IN (SELECT asset_id FROM _stale_asset_ids);"
            )
        elif table_name == "etf_fundamental_history":
            cursor.execute(
                "DELETE FROM etf_fundamental_history WHERE asset_id IN (SELECT asset_id FROM _stale_asset_ids);"
            )

    cursor.execute("DELETE FROM assets WHERE id IN (SELECT asset_id FROM _stale_asset_ids);")
    cursor.execute("DROP TABLE IF EXISTS _stale_asset_ids;")
    cursor.execute("DROP TABLE IF EXISTS _active_isins;")
    return len(stale_ids)


def migrate_portfolio_to_sqlite() -> None:
    """Reconciles ``portfolio_targets.json`` and ``portfolio.json`` into SQLite."""
    settings: Any = get_settings()
    db_path: Path = Path(settings.finance_db_file)
    targets_file: Path = DATA_DIR / "portfolio_targets.json"
    portfolio_file: Path = DATA_DIR / "portfolio.json"

    targets_data: dict[str, Any] = _load_json_object(
        targets_file, label="portfolio targets", required=True
    )
    portfolio_data: dict[str, Any] = _load_json_object(
        portfolio_file, label="portfolio positions", required=True
    )

    target_assets_raw: Any = targets_data.get("assets", [])
    if not isinstance(target_assets_raw, list) or not target_assets_raw:
        logger.warning("[migrate] No assets found in portfolio_targets.json to migrate.")
        return

    positions_by_isin: dict[str, tuple[float, float]] = _build_positions_by_isin(portfolio_data)

    logger.section("[migrate] Reconciling Portfolio Targets & Positions with SQLite")

    reconciled_isins: list[str] = []
    migrated_count: int = 0

    with get_db_context(str(db_path)) as conn:
        initialize_database(conn)
        cursor: sqlite3.Cursor = conn.cursor()

        for item in target_assets_raw:
            if not isinstance(item, dict):
                continue
            raw_isin: Any = item.get("isin")
            if not raw_isin or not str(raw_isin).strip():
                logger.warning("[migrate] Skipping target entry without a valid ISIN.")
                continue

            isin: str = str(raw_isin).strip().upper()
            name: str = str(item.get("name") or isin)
            yahoo_ticker: str = str(item.get("yahoo_ticker") or "")
            asset_type: str = str(item.get("asset_type") or "STOCK").upper()
            native_currency: str = str(item.get("native_currency") or "EUR").upper()
            xtb_name: str | None = (
                str(item["xtb_name"]) if item.get("xtb_name") is not None else None
            )
            xtb_ticker: str | None = (
                str(item["xtb_ticker"]) if item.get("xtb_ticker") is not None else None
            )
            just_etf_ticker: str | None = (
                str(item["just_etf_ticker"]) if item.get("just_etf_ticker") is not None else None
            )

            quantity, avg_price = positions_by_isin.get(isin, (0.0, 0.0))

            cursor.execute(
                """
                INSERT INTO assets (
                    isin, name, yahoo_ticker, quantity, average_buy_price,
                    asset_type, xtb_name, xtb_ticker, just_etf_ticker, native_currency
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(isin) DO UPDATE SET
                    name              = excluded.name,
                    yahoo_ticker      = excluded.yahoo_ticker,
                    quantity          = excluded.quantity,
                    average_buy_price = excluded.average_buy_price,
                    asset_type        = excluded.asset_type,
                    xtb_name          = excluded.xtb_name,
                    xtb_ticker        = excluded.xtb_ticker,
                    just_etf_ticker   = excluded.just_etf_ticker,
                    native_currency   = excluded.native_currency;
                """,
                (
                    isin,
                    name,
                    yahoo_ticker,
                    quantity,
                    avg_price,
                    asset_type,
                    xtb_name,
                    xtb_ticker,
                    just_etf_ticker,
                    native_currency,
                ),
            )
            reconciled_isins.append(isin)
            migrated_count += 1

        deleted_count: int = _delete_stale_assets(cursor, reconciled_isins)

    logger.success(
        f"[migrate] Reconciled {migrated_count} target assets and removed {deleted_count} "
        f"obsolete assets in SQLite ('{db_path}')."
    )


if __name__ == "__main__":
    migrate_portfolio_to_sqlite()
