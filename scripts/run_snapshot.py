"""
Orchestrates the portfolio snapshot pipeline: reads the XTB screenshot from snapshots/
(optionally pulling it from Google Drive), extracts structured data using Gemini Vision,
persists the snapshot to SQLite, and optionally backs up the updated database to Google Drive.

Usage:
    python scripts/run_snapshot.py [--screenshot FILE] [--pull-screenshot] [--no-push]
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT_DIR: Path = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from config import (  # noqa: E402
    Settings,
    get_gdrive_credentials_path,
    get_gdrive_token_path,
    get_settings,
)
from core.currency_exchange import get_exchange_rate  # noqa: E402
from core_services.gdrive import GDriveService  # noqa: E402
from core_services.gdrive.gdrive_auth import GoogleAuthError  # noqa: E402
from core_services.logger import logger  # noqa: E402
from infra.database.connection import get_db_context  # noqa: E402
from infra.database.schema import initialize_database  # noqa: E402
from scripts.extract_xtb_open_positions import (  # noqa: E402
    extract_data_from_screenshot,
    get_screenshot_path,
    pull_screenshot_from_gdrive,
)

RECONCILIATION_TOLERANCE_EUR: float = 0.20


def _get_asset_id(cursor: sqlite3.Cursor, yahoo_ticker: str, isin: str | None) -> int | None:
    """Resolves asset internal ID by ISIN or fallback Yahoo ticker."""
    if isin:
        cursor.execute("SELECT id FROM assets WHERE isin = ?", (isin,))
        row: sqlite3.Row | None = cursor.fetchone()
        if row:
            return int(row["id"])
    cursor.execute("SELECT id FROM assets WHERE yahoo_ticker = ?", (yahoo_ticker,))
    ticker_row: sqlite3.Row | None = cursor.fetchone()
    return int(ticker_row["id"]) if ticker_row else None


def _sync_assets_from_portfolio(cursor: sqlite3.Cursor, db_path: Path) -> None:
    """Upserts assets from portfolio.json into the assets table."""
    portfolio_path: Path = db_path.parent / "portfolio.json"
    if not portfolio_path.exists():
        return

    with open(portfolio_path, encoding="utf-8") as f:
        portfolio: dict[str, Any] = json.load(f)

    for item in portfolio.get("assets", []):
        isin: str | None = item.get("isin")
        yahoo_ticker: str = str(item.get("yahoo_ticker", ""))
        name: str = str(item.get("name", yahoo_ticker))
        asset_type: str = str(item.get("asset_type", "STOCK")).upper()
        native_currency: str = str(item.get("native_currency", "EUR")).upper()
        quantity: float = float(item.get("quantity", 0.0))
        avg_price: float = float(item.get("average_buy_price", 0.0))
        xtb_name: str | None = item.get("xtb_name")
        xtb_ticker: str | None = item.get("xtb_ticker")
        just_etf_ticker: str | None = item.get("just_etf_ticker")

        cursor.execute(
            """
            INSERT INTO assets (
                isin, name, yahoo_ticker, quantity, average_buy_price,
                asset_type, xtb_name, xtb_ticker, just_etf_ticker, native_currency
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(isin) DO UPDATE SET
                name              = excluded.name,
                yahoo_ticker      = COALESCE(NULLIF(excluded.yahoo_ticker, ''), assets.yahoo_ticker),
                quantity          = excluded.quantity,
                average_buy_price = excluded.average_buy_price,
                asset_type        = excluded.asset_type,
                xtb_name          = COALESCE(excluded.xtb_name, assets.xtb_name),
                xtb_ticker        = COALESCE(excluded.xtb_ticker, assets.xtb_ticker),
                just_etf_ticker   = COALESCE(excluded.just_etf_ticker, assets.just_etf_ticker),
                native_currency   = COALESCE(NULLIF(excluded.native_currency, ''), assets.native_currency)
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


def save_snapshot(snapshot: dict[str, Any], db_path: Path | None = None) -> None:
    """Persists a new portfolio snapshot directly to SQLite."""
    settings: Settings = get_settings()
    target_db_path: Path = db_path or settings.finance_db_file

    now_utc = datetime.now(UTC)
    snapshot_date: str = now_utc.strftime("%Y-%m-%d")
    timestamp: str = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    holdings_raw: list[dict[str, Any]] = (
        snapshot.get("holdings") or snapshot.get("assets") or snapshot.get("asset") or []
    )

    # 1. Filter active holdings (quantity > 0)
    active_holdings = [h for h in holdings_raw if float(h.get("quantity") or 0.0) > 0.0]

    if active_holdings:
        holdings_market_value_sum: float = round(
            sum(float(h.get("market_value_eur") or 0.0) for h in active_holdings),
            2,
        )
        holdings_invested_sum: float = round(
            sum(
                float(
                    h.get("total_cost_eur")
                    or (
                        float(h.get("market_value_eur") or 0.0)
                        - float(h.get("net_profit_eur") or 0.0)
                    )
                )
                for h in active_holdings
            ),
            2,
        )
        total_market_value: float = holdings_market_value_sum
        total_invested: float = holdings_invested_sum

        stocks_sum = round(
            sum(
                float(h.get("market_value_eur") or 0.0)
                for h in active_holdings
                if str(h.get("asset_type") or "").upper() == "STOCK"
            ),
            2,
        )
        etfs_sum = round(
            sum(
                float(h.get("market_value_eur") or 0.0)
                for h in active_holdings
                if str(h.get("asset_type") or "").upper() == "ETF"
            ),
            2,
        )
        breakdown: dict[str, float] = {"stocks_eur": stocks_sum, "etfs_eur": etfs_sum}
    else:
        # Fallback for aggregate-only snapshots without detailed line items
        total_market_value = float(snapshot.get("total_market_value_eur", 0.0))
        total_invested = float(snapshot.get("total_invested_eur", 0.0))
        breakdown = dict(snapshot.get("breakdown") or {})
        holdings_market_value_sum = total_market_value

    if total_market_value <= 0.0:
        logger.error(
            "[snapshot] Aborting snapshot: Invalid or missing portfolio data detected "
            f"(total_market_value_eur: €{total_market_value})."
        )
        sys.exit(1)

    unrealized_pnl: float = round(
        float(snapshot.get("unrealized_pnl_eur", total_market_value - total_invested)), 2
    )
    unrealized_pct: float = round(
        float(
            snapshot.get(
                "unrealized_pnl_pct",
                (unrealized_pnl / total_invested * 100.0) if total_invested > 0 else 0.0,
            )
        ),
        2,
    )
    raw_rates = snapshot.get("currencies_rate")
    rates_and_metadata: dict[str, Any] = dict(raw_rates) if isinstance(raw_rates, dict) else {}
    if not rates_and_metadata.get("EURUSD"):
        try:
            live_eurusd = get_exchange_rate("EUR", "USD")
            if live_eurusd:
                rates_and_metadata["EURUSD"] = round(live_eurusd, 4)
        except Exception as e:
            logger.warning(f"[snapshot] Could not fetch live EUR/USD rate: {e}")

    free_funds: Any = (
        snapshot["free_funds_eur"]
        if snapshot.get("free_funds_eur") is not None
        else snapshot.get("free_funds")
    )
    account_equity: Any = (
        snapshot["account_equity_eur"]
        if snapshot.get("account_equity_eur") is not None
        else snapshot.get("my_trades_value")
    )
    free_funds_val: float | None = float(free_funds) if free_funds is not None else None
    account_equity_val: float | None = float(account_equity) if account_equity is not None else None

    if free_funds_val is not None:
        rates_and_metadata["free_funds_eur"] = free_funds_val
    if account_equity_val is not None:
        rates_and_metadata["account_equity_eur"] = account_equity_val

    # Reconciliation check: account_equity_eur - free_funds_eur vs holdings_market_value_sum
    if account_equity_val is not None and free_funds_val is not None:
        expected_portfolio_value = round(account_equity_val - free_funds_val, 2)
        discrepancy = round(abs(holdings_market_value_sum - expected_portfolio_value), 2)
        if discrepancy > RECONCILIATION_TOLERANCE_EUR:
            logger.warning(
                f"[snapshot] Reconciliation discrepancy detected: Active holdings sum "
                f"(€{holdings_market_value_sum:,.2f}) differs from expected equity - free funds "
                f"(€{account_equity_val:,.2f} - €{free_funds_val:,.2f} = €{expected_portfolio_value:,.2f}) "
                f"by €{discrepancy:,.2f} (tolerance: €{RECONCILIATION_TOLERANCE_EUR:.2f})."
            )
        else:
            logger.info(
                f"[snapshot] Portfolio reconciliation verified: €{holdings_market_value_sum:,.2f} "
                f"matches expected equity - free funds within €{RECONCILIATION_TOLERANCE_EUR:.2f} tolerance."
            )

    currencies_json: str = json.dumps(rates_and_metadata)
    breakdown_json: str = json.dumps(breakdown)

    try:
        with get_db_context(str(target_db_path)) as conn:
            initialize_database(conn)
            cursor: sqlite3.Cursor = conn.cursor()

            _sync_assets_from_portfolio(cursor, target_db_path)

            cursor.execute(
                "DELETE FROM portfolio_snapshots WHERE timestamp LIKE ?",
                (f"{snapshot_date}%",),
            )

            cursor.execute(
                """
                INSERT INTO portfolio_snapshots (
                    timestamp, total_invested_eur, total_market_value_eur,
                    unrealized_pnl_eur, unrealized_pnl_pct,
                    currencies_rate_json, breakdown_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    timestamp,
                    total_invested,
                    total_market_value,
                    unrealized_pnl,
                    unrealized_pct,
                    currencies_json,
                    breakdown_json,
                ),
            )
            if cursor.lastrowid is None:
                raise RuntimeError("Failed to retrieve inserted portfolio_snapshots row ID.")
            snapshot_id: int = int(cursor.lastrowid)

            # Reset active quantities to 0.0 before applying current snapshot
            # This cleanly separates active holdings from watchlist items
            cursor.execute("UPDATE assets SET quantity = 0.0")

            for item in holdings_raw:
                yahoo_ticker: str = str(item.get("yahoo_ticker") or item.get("ticker", ""))
                isin: str | None = item.get("isin")
                native_currency: str = str(
                    item.get("native_currency") or item.get("currency") or "EUR"
                ).upper()
                currency_suffix: str = native_currency.lower()

                asset_id: int | None = _get_asset_id(cursor, yahoo_ticker, isin)
                if asset_id is None:
                    logger.warning(
                        f"[snapshot] Asset '{yahoo_ticker}' not found in assets table — skipping."
                    )
                    continue

                quantity: float = float(item.get("quantity", 0.0))
                market_value_eur: float = float(item.get("market_value_eur", 0.0))
                net_profit_eur: float = float(item.get("net_profit_eur", 0.0))
                total_cost_eur: float = float(
                    item.get("total_cost_eur") or (market_value_eur - net_profit_eur)
                )
                native_price: float = float(
                    item.get(f"market_price_{currency_suffix}")
                    or item.get("market_price", 0.0)
                    or 0.0
                )

                cursor.execute(
                    """
                    INSERT OR IGNORE INTO asset_snapshots (
                        snapshot_id, asset_id, quantity, invested_eur,
                        native_price, native_currency, value_eur
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        snapshot_id,
                        asset_id,
                        quantity,
                        total_cost_eur,
                        native_price,
                        native_currency,
                        market_value_eur,
                    ),
                )

                avg_buy_price = float(
                    item.get(f"average_buy_price_{currency_suffix}")
                    or item.get("average_buy_price", 0.0)
                    or (total_cost_eur / quantity if quantity > 0 else 0.0)
                )

                # Synchronize live active position in master assets table
                cursor.execute(
                    """
                    UPDATE assets
                    SET quantity = ?, average_buy_price = ?
                    WHERE id = ?
                    """,
                    (quantity, avg_buy_price, asset_id),
                )

        logger.success(
            f"[snapshot] Snapshot for {snapshot_date} saved to SQLite "
            f"(total: €{total_market_value}, P&L: €{unrealized_pnl:+.2f})."
        )

    except Exception as error:
        logger.error(f"[snapshot] Failed to save snapshot: {error}")
        sys.exit(1)


def _resolve_oauth_path(
    configured_path: str | Path | None,
    fallback: Callable[[], Path],
) -> Path:
    """Resolve an OAuth file path, falling back when unset, blank, or '.'."""
    if configured_path is None:
        return fallback()
    raw: str = str(configured_path).strip()
    if not raw or raw == ".":
        return fallback()
    resolved: Path = Path(raw).expanduser()
    if resolved == Path("."):
        return fallback()
    return resolved


def push_to_gdrive() -> None:
    """Back up the SQLite database to Google Drive (fail-closed).

    Exits with status code ``1`` if Google Drive service initialization fails,
    authentication fails, or the upload fails or returns ``None``.
    """
    settings: Settings = get_settings()
    db_path: Path = settings.finance_db_file

    if not db_path.exists():
        logger.warning("[snapshot] Database file not found — skipping GDrive backup.")
        return

    folder_id: str | None = settings.gdrive_snapshots_folder_id or settings.gdrive_data_folder_id
    credentials_path: Path = _resolve_oauth_path(
        settings.gdrive_credentials_file,
        get_gdrive_credentials_path,
    )
    token_path: Path = _resolve_oauth_path(
        settings.gdrive_token_file,
        get_gdrive_token_path,
    )
    try:
        drive: GDriveService = GDriveService(
            credentials_path=credentials_path,
            token_path=token_path,
            folder_id=folder_id,
        )
    except Exception as error:
        logger.error(f"[snapshot] Failed to initialize Google Drive service: {error}")
        sys.exit(1)

    try:
        file_id: str | None = drive.upload_file(
            file_path=db_path,
            mime_type="application/x-sqlite3",
            overwrite=True,
        )
    except (GoogleAuthError, FileNotFoundError) as error:
        logger.error(f"[snapshot] Google Drive authentication/service failure: {error}")
        sys.exit(1)
    except Exception as error:
        logger.error(f"[snapshot] Error syncing with Google Drive: {error}")
        sys.exit(1)

    if file_id is None:
        logger.error("[snapshot] Could not back up database to Google Drive.")
        sys.exit(1)

    logger.success("[snapshot] Database successfully updated on Google Drive.")


def main(argv: Sequence[str] | None = None) -> None:
    """CLI entrypoint for the automated XTB portfolio snapshot pipeline."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Extract XTB screenshot from snapshots/ and persist portfolio snapshot."
    )
    parser.add_argument(
        "--screenshot",
        default=None,
        help="Optional screenshot filename (in snapshots/) or explicit path.",
    )
    parser.add_argument(
        "--pull-screenshot",
        action="store_true",
        help="Download the screenshot from Google Drive into snapshots/ before extraction.",
    )
    parser.add_argument(
        "--no-push",
        action="store_true",
        help="Skip pushing finances.db to Google Drive after persisting the snapshot.",
    )
    args: argparse.Namespace = parser.parse_args(argv)

    logger.info("[snapshot] Starting automated XTB portfolio snapshot pipeline...")

    # 1. Resolve (or pull) the broker screenshot from snapshots/
    if args.pull_screenshot:
        image_path: Path = pull_screenshot_from_gdrive(filename=args.screenshot)
    else:
        image_path = get_screenshot_path(screenshot=args.screenshot)

    # 2. Extract structured open positions using the Gemini Vision API
    snapshot_data: dict[str, Any] = extract_data_from_screenshot(image_path)

    # 3. Persist the structured snapshot to the local SQLite database
    save_snapshot(snapshot_data)

    # 4. Optionally upload the updated SQLite database backup to Google Drive
    if args.no_push:
        logger.info("[snapshot] Skipping Google Drive database push (--no-push).")
    else:
        push_to_gdrive()


if __name__ == "__main__":
    main()
