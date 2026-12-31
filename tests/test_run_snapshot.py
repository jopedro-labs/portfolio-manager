"""Unit tests for portfolio snapshot persistence and reconciliation logic."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from infra.database.connection import get_db_context
from infra.database.schema import create_tables
from scripts.run_snapshot import RECONCILIATION_TOLERANCE_EUR, save_snapshot


def _setup_test_db(db_path: Path) -> None:
    with get_db_context(db_path) as conn:
        create_tables(conn)
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO assets (id, isin, yahoo_ticker, name, asset_type, quantity, average_buy_price, native_currency) "
            "VALUES (1, 'US0378331005', 'AAPL', 'Apple Inc.', 'STOCK', 0.0, 150.0, 'USD')"
        )
        cur.execute(
            "INSERT INTO assets (id, isin, yahoo_ticker, name, asset_type, quantity, average_buy_price, native_currency) "
            "VALUES (2, 'IE00B4L5Y983', 'EUNL.DE', 'Core MSCI World', 'ETF', 0.0, 80.0, 'EUR')"
        )
        cur.execute(
            "INSERT INTO assets (id, isin, yahoo_ticker, name, asset_type, quantity, average_buy_price, native_currency) "
            "VALUES (3, 'US5949181045', 'MSFT', 'Microsoft Corporation', 'STOCK', 0.0, 300.0, 'USD')"
        )


def test_save_snapshot_calculates_totals_from_active_holdings_only(tmp_path: Path) -> None:
    db_path = tmp_path / "test_finances.db"
    _setup_test_db(db_path)

    snapshot_payload = {
        "date": "2026-11-28",
        "account_equity_eur": 1500.00,
        "free_funds_eur": 500.00,
        "holdings": [
            {
                "yahoo_ticker": "AAPL",
                "isin": "US0378331005",
                "asset_type": "STOCK",
                "quantity": 2.0,
                "market_value_eur": 400.00,
                "net_profit_eur": 50.00,
            },
            {
                "yahoo_ticker": "EUNL.DE",
                "isin": "IE00B4L5Y983",
                "asset_type": "ETF",
                "quantity": 5.0,
                "market_value_eur": 600.00,
                "net_profit_eur": -20.00,
            },
            {
                "yahoo_ticker": "MSFT",
                "isin": "US5949181045",
                "asset_type": "STOCK",
                "quantity": 0.0,  # Watchlist item: must not contribute to totals
                "market_value_eur": 0.00,
                "net_profit_eur": 0.00,
            },
        ],
    }

    save_snapshot(snapshot_payload, db_path=db_path)

    with get_db_context(db_path) as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM portfolio_snapshots ORDER BY id DESC LIMIT 1")
        row = cur.fetchone()

        assert row is not None
        # Market value strictly equals 400.00 + 600.00 = 1000.00 (free_funds 500.00 is NOT added)
        assert row["total_market_value_eur"] == 1000.00
        # Invested capital strictly equals (400 - 50) + (600 - (-20)) = 350 + 620 = 970.00
        assert row["total_invested_eur"] == 970.00
        assert row["unrealized_pnl_eur"] == 30.00

        # Metadata holds liquidity details
        rates_meta = json.loads(row["currencies_rate_json"])
        assert rates_meta["free_funds_eur"] == 500.00
        assert rates_meta["account_equity_eur"] == 1500.00

        # Breakdown reflects active stocks and ETFs only
        breakdown = json.loads(row["breakdown_json"])
        assert breakdown["stocks_eur"] == 400.00
        assert breakdown["etfs_eur"] == 600.00


def test_save_snapshot_supports_aggregate_only_payload(tmp_path: Path) -> None:
    db_path = tmp_path / "test_aggregate.db"
    _setup_test_db(db_path)

    aggregate_payload = {
        "date": "2026-11-28",
        "total_market_value_eur": 2000.00,
        "total_invested_eur": 1800.00,
        "breakdown": {"stocks_eur": 1200.00, "etfs_eur": 800.00},
        "holdings": [],  # Empty holdings list (e.g. mock or summary-only snapshot)
    }

    save_snapshot(aggregate_payload, db_path=db_path)

    with get_db_context(db_path) as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM portfolio_snapshots ORDER BY id DESC LIMIT 1")
        row = cur.fetchone()

        assert row is not None
        assert row["total_market_value_eur"] == 2000.00
        assert row["total_invested_eur"] == 1800.00
        breakdown = json.loads(row["breakdown_json"])
        assert breakdown["stocks_eur"] == 1200.00
        assert breakdown["etfs_eur"] == 800.00


def test_save_snapshot_reconciliation_warning_on_discrepancy(tmp_path: Path) -> None:
    db_path = tmp_path / "test_recon.db"
    _setup_test_db(db_path)

    # Expected equity - free_funds = 1500 - 500 = 1000.00, but holdings sum is 900.00 (diff 100.00 > tolerance)
    payload_with_discrepancy = {
        "date": "2026-11-28",
        "account_equity_eur": 1500.00,
        "free_funds_eur": 500.00,
        "holdings": [
            {
                "yahoo_ticker": "AAPL",
                "isin": "US0378331005",
                "asset_type": "STOCK",
                "quantity": 2.0,
                "market_value_eur": 900.00,
                "net_profit_eur": 50.00,
            }
        ],
    }

    with patch("scripts.run_snapshot.logger.warning") as mock_warning:
        save_snapshot(payload_with_discrepancy, db_path=db_path)
        assert mock_warning.called
        warning_msg = mock_warning.call_args[0][0]
        assert "Reconciliation discrepancy detected" in warning_msg
        assert str(RECONCILIATION_TOLERANCE_EUR) in warning_msg


def test_save_snapshot_supports_etf_only_portfolio_and_zero_free_funds(tmp_path: Path) -> None:
    """Verify 100%-ETF portfolios and zero free_funds_eur persist without aborting."""
    db_path = tmp_path / "test_etf_only.db"
    _setup_test_db(db_path)

    payload = {
        "date": "2026-12-26",
        "account_equity_eur": 800.00,
        "free_funds_eur": 0.0,
        "holdings": [
            {
                "yahoo_ticker": "EUNL.DE",
                "isin": "IE00B4L5Y983",
                "asset_type": "ETF",
                "quantity": 10.0,
                "market_value_eur": 800.00,
                "net_profit_eur": 40.00,
            }
        ],
    }

    save_snapshot(payload, db_path=db_path)

    with get_db_context(db_path) as conn:
        row = conn.execute("SELECT * FROM portfolio_snapshots ORDER BY id DESC LIMIT 1").fetchone()
        assert row is not None
        assert row["total_market_value_eur"] == 800.00
        rates_meta = json.loads(row["currencies_rate_json"])
        assert rates_meta["free_funds_eur"] == 0.0
        breakdown = json.loads(row["breakdown_json"])
        assert breakdown["stocks_eur"] == 0.0
        assert breakdown["etfs_eur"] == 800.00


def test_get_screenshot_path_defaults_to_snapshots_dir(tmp_path: Path) -> None:
    """Resolves default screenshot and latest image fallback from snapshots_dir."""
    from scripts.extract_xtb_open_positions import get_screenshot_path

    default_img = tmp_path / "xtb_screenshot.png"
    default_img.write_bytes(b"png-bytes")
    assert get_screenshot_path(snapshots_dir=tmp_path) == default_img

    default_img.unlink()
    older = tmp_path / "2026-12-01.jpg"
    newer = tmp_path / "2026-12-02.jpeg"
    older.write_bytes(b"jpg-old")
    newer.write_bytes(b"jpg-new")
    assert get_screenshot_path(screenshot="2026-12-01.jpg", snapshots_dir=tmp_path) == older
    assert get_screenshot_path(snapshots_dir=tmp_path) in {older, newer}


def test_infer_image_mime_type_supports_png_and_jpeg(tmp_path: Path) -> None:
    """Infers image/png and image/jpeg and rejects unsupported extensions."""
    from scripts.extract_xtb_open_positions import infer_image_mime_type

    assert infer_image_mime_type(tmp_path / "shot.png") == "image/png"
    assert infer_image_mime_type(tmp_path / "shot.JPG") == "image/jpeg"
    assert infer_image_mime_type(tmp_path / "shot.jpeg") == "image/jpeg"
    with pytest.raises(ValueError, match="Unsupported screenshot format"):
        infer_image_mime_type(tmp_path / "shot.gif")


def test_pull_screenshot_from_gdrive_downloads_latest_and_fails_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Downloads latest image from GDrive into snapshots_dir and exits 1 on failure."""
    import scripts.extract_xtb_open_positions as extractor

    fake_settings = SimpleNamespace(
        gdrive_xtb_open_positions_folder_id="folder-xtb-123",
        gdrive_snapshots_folder_id="folder-snap-456",
        gdrive_credentials_file=tmp_path / "client_secret.json",
        gdrive_token_file=tmp_path / "gdrive_token.json",
    )
    mock_service = MagicMock()
    mock_service.list_files.return_value = [
        {"name": "notes.txt", "modifiedTime": "2026-12-29T10:00:00Z"},
        {"name": "older.png", "modifiedTime": "2026-12-28T10:00:00Z"},
        {"name": "latest.jpg", "modifiedTime": "2026-12-29T12:00:00Z"},
    ]

    def _fake_download(
        file_name: str, destination_path: Path, folder_id: str | None = None
    ) -> bool:
        destination_path.write_bytes(b"img-data")
        return True

    mock_service.download_file.side_effect = _fake_download
    monkeypatch.setattr(extractor, "settings", fake_settings)
    monkeypatch.setattr(extractor, "GDriveService", MagicMock(return_value=mock_service))

    downloaded = extractor.pull_screenshot_from_gdrive(snapshots_dir=tmp_path)
    assert downloaded == tmp_path / "latest.jpg"
    assert downloaded.exists()

    # Fail closed when download returns False
    mock_service.download_file.side_effect = None
    mock_service.download_file.return_value = False
    with pytest.raises(SystemExit) as exc_info:
        extractor.pull_screenshot_from_gdrive(filename="latest.jpg", snapshots_dir=tmp_path)
    assert exc_info.value.code == 1


def test_run_snapshot_main_supports_no_push_and_screenshot_flag(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CLI main() passes --screenshot and skips GDrive push when --no-push is set."""
    import scripts.run_snapshot as run_snapshot

    img = tmp_path / "custom.png"
    img.write_bytes(b"png")

    mock_get = MagicMock(return_value=img)
    mock_extract = MagicMock(return_value={"holdings": []})
    mock_save = MagicMock()
    mock_push = MagicMock()

    monkeypatch.setattr(run_snapshot, "get_screenshot_path", mock_get)
    monkeypatch.setattr(run_snapshot, "extract_data_from_screenshot", mock_extract)
    monkeypatch.setattr(run_snapshot, "save_snapshot", mock_save)
    monkeypatch.setattr(run_snapshot, "push_to_gdrive", mock_push)

    run_snapshot.main(["--screenshot", str(img), "--no-push"])

    mock_get.assert_called_once_with(screenshot=str(img))
    mock_extract.assert_called_once_with(img)
    mock_save.assert_called_once_with({"holdings": []})
    mock_push.assert_not_called()


def test_push_to_gdrive_fails_closed_on_none_or_exception(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """push_to_gdrive() exits with code 1 when upload returns None or raises."""
    import scripts.run_snapshot as run_snapshot

    db_file = tmp_path / "finances.db"
    db_file.write_bytes(b"sqlite")
    fake_settings = SimpleNamespace(
        finance_db_file=db_file,
        gdrive_snapshots_folder_id="folder-snap-123",
        gdrive_data_folder_id="folder-data-456",
        gdrive_credentials_file=tmp_path / "client_secret.json",
        gdrive_token_file=tmp_path / "gdrive_token.json",
    )
    mock_service = MagicMock()
    mock_service.upload_file.return_value = None
    monkeypatch.setattr(run_snapshot, "get_settings", lambda: fake_settings)
    monkeypatch.setattr(run_snapshot, "GDriveService", MagicMock(return_value=mock_service))

    with pytest.raises(SystemExit) as exc_none:
        run_snapshot.push_to_gdrive()
    assert exc_none.value.code == 1

    mock_service.upload_file.side_effect = RuntimeError("network reset")
    with pytest.raises(SystemExit) as exc_err:
        run_snapshot.push_to_gdrive()
    assert exc_err.value.code == 1


def test_run_snapshot_pull_screenshot_fails_closed_without_local_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """--pull-screenshot aborts on remote pull failure without falling back to local files."""
    import scripts.run_snapshot as run_snapshot

    stale_local = tmp_path / "xtb_screenshot.png"
    stale_local.write_bytes(b"stale-local-png")

    mock_pull = MagicMock(side_effect=SystemExit(1))
    mock_get_local = MagicMock(return_value=stale_local)
    mock_extract = MagicMock()
    mock_save = MagicMock()
    mock_push = MagicMock()

    monkeypatch.setattr(run_snapshot, "pull_screenshot_from_gdrive", mock_pull)
    monkeypatch.setattr(run_snapshot, "get_screenshot_path", mock_get_local)
    monkeypatch.setattr(run_snapshot, "extract_data_from_screenshot", mock_extract)
    monkeypatch.setattr(run_snapshot, "save_snapshot", mock_save)
    monkeypatch.setattr(run_snapshot, "push_to_gdrive", mock_push)

    with pytest.raises(SystemExit) as exc_info:
        run_snapshot.main(["--pull-screenshot", "--no-push"])

    assert exc_info.value.code == 1
    mock_pull.assert_called_once_with(filename=None)
    mock_get_local.assert_not_called()
    mock_extract.assert_not_called()
    mock_save.assert_not_called()
    mock_push.assert_not_called()


def test_makefile_snapshot_target_pulls_remote_screenshot() -> None:
    """make snapshot must pull the remote screenshot instead of using stale local files."""
    makefile_text = (Path(__file__).resolve().parent.parent / "Makefile").read_text(
        encoding="utf-8"
    )
    in_snapshot = False
    snapshot_lines: list[str] = []
    for line in makefile_text.splitlines():
        if line.startswith("snapshot:"):
            in_snapshot = True
            continue
        if in_snapshot:
            if line.startswith("\t"):
                snapshot_lines.append(line.strip())
            else:
                break

    recipe = "\n".join(snapshot_lines)
    assert "scripts/gdrive_db_sync.py --pull" in recipe
    assert "scripts/gdrive_jsons_sync.py --pull" in recipe
    assert "scripts/run_snapshot.py --pull-screenshot" in recipe
    assert "scripts/gdrive_db_sync.py --push" in recipe
