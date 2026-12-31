"""Unit tests for scripts/gdrive_db_sync.py."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import scripts.gdrive_db_sync as gdrive_db_sync
from core_services.gdrive.gdrive_auth import GoogleAuthError


def _make_settings(
    tmp_path: Path, database_folder_id: str | None = "folder-database-123"
) -> SimpleNamespace:
    return SimpleNamespace(
        gdrive_database_folder_id=database_folder_id,
        gdrive_snapshots_folder_id="folder-snapshots-999",
        gdrive_data_folder_id="folder-data-456",
        gdrive_credentials_file=str(tmp_path / "client_secret.json"),
        gdrive_token_file=str(tmp_path / "gdrive_token.json"),
    )


def test_sync_database_to_gdrive_success(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Logs success and returns cleanly when database upload returns a file ID."""
    db_file: Path = tmp_path / "finances.db"
    db_file.write_bytes(b"sqlite-data")

    mock_service: MagicMock = MagicMock()
    mock_service.upload_file.return_value = "drive-file-id-123"
    mock_cls: MagicMock = MagicMock(return_value=mock_service)

    monkeypatch.setattr(gdrive_db_sync, "DEFAULT_DB_PATH", db_file)
    monkeypatch.setattr(gdrive_db_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_db_sync, "GDriveService", mock_cls)

    gdrive_db_sync.sync_database_to_gdrive()

    mock_service.upload_file.assert_called_once_with(db_file, overwrite=True)
    captured = capsys.readouterr()
    assert "Database successfully synchronized with Google Drive." in captured.out
    assert captured.err == ""


def test_sync_database_to_gdrive_missing_local_db(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Logs warning and returns cleanly without initializing Drive when local DB is missing."""
    missing_db: Path = tmp_path / "missing.db"
    mock_cls: MagicMock = MagicMock()

    monkeypatch.setattr(gdrive_db_sync, "DEFAULT_DB_PATH", missing_db)
    monkeypatch.setattr(gdrive_db_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_db_sync, "GDriveService", mock_cls)

    gdrive_db_sync.sync_database_to_gdrive()

    mock_cls.assert_not_called()
    captured = capsys.readouterr()
    assert "Local database not found" in captured.out


def test_sync_database_to_gdrive_upload_returns_none_exits_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Logs error and exits with code 1 when upload_file returns None."""
    db_file: Path = tmp_path / "finances.db"
    db_file.write_bytes(b"sqlite-data")

    mock_service: MagicMock = MagicMock()
    mock_service.upload_file.return_value = None
    mock_cls: MagicMock = MagicMock(return_value=mock_service)

    monkeypatch.setattr(gdrive_db_sync, "DEFAULT_DB_PATH", db_file)
    monkeypatch.setattr(gdrive_db_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_db_sync, "GDriveService", mock_cls)

    with pytest.raises(SystemExit) as exc_info:
        gdrive_db_sync.sync_database_to_gdrive()

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "Failed to upload database to Google Drive." in captured.err
    assert "Database successfully synchronized" not in captured.out


def test_sync_database_to_gdrive_service_init_failure_exits_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Logs error and exits with code 1 when GDriveService initialization fails."""
    db_file: Path = tmp_path / "finances.db"
    db_file.write_bytes(b"sqlite-data")

    mock_cls: MagicMock = MagicMock(side_effect=FileNotFoundError("Missing credentials file"))

    monkeypatch.setattr(gdrive_db_sync, "DEFAULT_DB_PATH", db_file)
    monkeypatch.setattr(gdrive_db_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_db_sync, "GDriveService", mock_cls)

    with pytest.raises(SystemExit) as exc_info:
        gdrive_db_sync.sync_database_to_gdrive()

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "Failed to initialize Google Drive service" in captured.err


def test_sync_database_to_gdrive_auth_failure_during_upload_exits_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Logs auth failure and exits with code 1 when upload_file raises GoogleAuthError."""
    db_file: Path = tmp_path / "finances.db"
    db_file.write_bytes(b"sqlite-data")

    mock_service: MagicMock = MagicMock()
    mock_service.upload_file.side_effect = GoogleAuthError(
        "invalid_grant: Token has been expired or revoked."
    )
    mock_cls: MagicMock = MagicMock(return_value=mock_service)

    monkeypatch.setattr(gdrive_db_sync, "DEFAULT_DB_PATH", db_file)
    monkeypatch.setattr(gdrive_db_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_db_sync, "GDriveService", mock_cls)

    with pytest.raises(SystemExit) as exc_info:
        gdrive_db_sync.sync_database_to_gdrive()

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "authentication/service initialization failed" in captured.err
    assert "Database successfully synchronized" not in captured.out


def test_sync_database_to_gdrive_unexpected_exception_exits_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Logs error and exits with code 1 when upload_file raises an unexpected exception."""
    db_file: Path = tmp_path / "finances.db"
    db_file.write_bytes(b"sqlite-data")

    mock_service: MagicMock = MagicMock()
    mock_service.upload_file.side_effect = RuntimeError("Connection reset")
    mock_cls: MagicMock = MagicMock(return_value=mock_service)

    monkeypatch.setattr(gdrive_db_sync, "DEFAULT_DB_PATH", db_file)
    monkeypatch.setattr(gdrive_db_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_db_sync, "GDriveService", mock_cls)

    with pytest.raises(SystemExit) as exc_info:
        gdrive_db_sync.sync_database_to_gdrive()

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "Error uploading database 'finances.db' to Google Drive" in captured.err


def test_main_propagates_exit_1_on_db_push_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies CLI main() exits with code 1 for default and --push invocations on failure."""
    db_file: Path = tmp_path / "finances.db"
    db_file.write_bytes(b"sqlite-data")

    mock_service: MagicMock = MagicMock()
    mock_service.upload_file.return_value = None
    mock_cls: MagicMock = MagicMock(return_value=mock_service)

    monkeypatch.setattr(gdrive_db_sync, "DEFAULT_DB_PATH", db_file)
    monkeypatch.setattr(gdrive_db_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_db_sync, "GDriveService", mock_cls)

    for argv in ([], ["--push"]):
        with pytest.raises(SystemExit) as exc_info:
            gdrive_db_sync.main(argv)
        assert exc_info.value.code == 1


def test_pull_database_from_gdrive_resolves_dot_oauth_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Falls back to default OAuth paths when settings contain '.' from blank env vars."""
    db_file: Path = tmp_path / "finances.db"
    expected_creds: Path = tmp_path / "credentials" / "google" / "client_secret.json"
    expected_token: Path = tmp_path / "credentials" / "google" / "gdrive_token.json"

    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("CORE_LIB_CONFIG_DIR", raising=False)
    monkeypatch.delenv("GDRIVE_CREDENTIALS_PATH", raising=False)
    monkeypatch.delenv("GDRIVE_TOKEN_PATH", raising=False)
    monkeypatch.delenv("GDRIVE_ACCOUNT_SUBPATH", raising=False)

    dot_settings: SimpleNamespace = SimpleNamespace(
        gdrive_database_folder_id="folder-database-123",
        gdrive_snapshots_folder_id="folder-snapshots-999",
        gdrive_data_folder_id="folder-data-456",
        gdrive_credentials_file=Path("."),
        gdrive_token_file=Path("."),
    )
    mock_service: MagicMock = MagicMock()
    mock_service.download_file.return_value = True
    mock_cls: MagicMock = MagicMock(return_value=mock_service)

    monkeypatch.setattr(gdrive_db_sync, "DEFAULT_DB_PATH", db_file)
    monkeypatch.setattr(gdrive_db_sync, "settings", dot_settings)
    monkeypatch.setattr(gdrive_db_sync, "GDriveService", mock_cls)

    gdrive_db_sync.pull_database_from_gdrive()

    mock_cls.assert_called_once_with(
        credentials_path=expected_creds,
        token_path=expected_token,
        folder_id="folder-database-123",
    )
    mock_service.download_file.assert_called_once_with(
        file_name=db_file.name,
        destination_path=db_file,
    )


def test_pull_database_from_gdrive_fails_closed_when_download_returns_false(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Exits with code 1 when download_file returns False unless allow_missing=True."""
    db_file: Path = tmp_path / "finances.db"
    mock_service: MagicMock = MagicMock()
    mock_service.download_file.return_value = False
    mock_cls: MagicMock = MagicMock(return_value=mock_service)

    monkeypatch.setattr(gdrive_db_sync, "DEFAULT_DB_PATH", db_file)
    monkeypatch.setattr(gdrive_db_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_db_sync, "GDriveService", mock_cls)

    with pytest.raises(SystemExit) as exc_info:
        gdrive_db_sync.pull_database_from_gdrive()

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "Failed to download" in captured.err


def test_pull_database_from_gdrive_allow_missing_opt_in(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Allows starting fresh only when --allow-missing is explicitly passed."""
    db_file: Path = tmp_path / "finances.db"
    mock_service: MagicMock = MagicMock()
    mock_service.download_file.return_value = False
    mock_cls: MagicMock = MagicMock(return_value=mock_service)

    monkeypatch.setattr(gdrive_db_sync, "DEFAULT_DB_PATH", db_file)
    monkeypatch.setattr(gdrive_db_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_db_sync, "GDriveService", mock_cls)

    gdrive_db_sync.main(["--pull", "--allow-missing"])

    captured = capsys.readouterr()
    assert "starting fresh" in captured.out


def test_pull_database_from_gdrive_auth_error_exits_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Logs auth error and exits with code 1 when download_file raises GoogleAuthError."""
    db_file: Path = tmp_path / "finances.db"
    mock_service: MagicMock = MagicMock()
    mock_service.download_file.side_effect = GoogleAuthError("token revoked")
    mock_cls: MagicMock = MagicMock(return_value=mock_service)

    monkeypatch.setattr(gdrive_db_sync, "DEFAULT_DB_PATH", db_file)
    monkeypatch.setattr(gdrive_db_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_db_sync, "GDriveService", mock_cls)

    with pytest.raises(SystemExit) as exc_info:
        gdrive_db_sync.pull_database_from_gdrive()

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "authentication/service initialization failed" in captured.err


def test_db_sync_fails_closed_when_database_folder_id_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Both push and pull exit 1 when GDRIVE_DATABASE_FOLDER_ID is unset (no fallback)."""
    db_file: Path = tmp_path / "finances.db"
    db_file.write_bytes(b"sqlite-data")
    mock_cls: MagicMock = MagicMock()

    monkeypatch.setattr(gdrive_db_sync, "DEFAULT_DB_PATH", db_file)
    monkeypatch.setattr(
        gdrive_db_sync, "settings", _make_settings(tmp_path, database_folder_id=None)
    )
    monkeypatch.setattr(gdrive_db_sync, "GDriveService", mock_cls)

    with pytest.raises(SystemExit) as push_exc:
        gdrive_db_sync.sync_database_to_gdrive()
    assert push_exc.value.code == 1

    with pytest.raises(SystemExit) as pull_exc:
        gdrive_db_sync.pull_database_from_gdrive()
    assert pull_exc.value.code == 1

    mock_cls.assert_not_called()
    captured = capsys.readouterr()
    assert "GDRIVE_DATABASE_FOLDER_ID" in captured.err


def test_settings_maps_gdrive_database_folder_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Settings exposes GDRIVE_DATABASE_FOLDER_ID as gdrive_database_folder_id."""
    from config import Settings

    monkeypatch.setenv("GDRIVE_DATABASE_FOLDER_ID", "folder-db-canonical")
    s = Settings(
        _env_file=None,
        gemini_api_key="test-key",
        gemini_model="test-model",
    )
    assert s.gdrive_database_folder_id == "folder-db-canonical"
