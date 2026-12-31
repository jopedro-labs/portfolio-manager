"""Unit tests for scripts/gdrive_jsons_sync.py."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import scripts.gdrive_jsons_sync as gdrive_jsons_sync
from core_services.gdrive.gdrive_auth import GoogleAuthError


def _make_settings(tmp_path: Path) -> SimpleNamespace:
    return SimpleNamespace(
        gdrive_data_folder_id="folder-data-123",
        gdrive_credentials_file=str(tmp_path / "client_secret.json"),
        gdrive_token_file=str(tmp_path / "gdrive_token.json"),
    )


def test_push_json_files_success(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Uploads all JSON files and logs success when every file returns a file ID."""
    (tmp_path / "portfolio.json").write_text("{}", encoding="utf-8")
    (tmp_path / "portfolio_targets.json").write_text("{}", encoding="utf-8")

    mock_service: MagicMock = MagicMock()
    mock_service.upload_file.side_effect = ["id-1", "id-2"]

    monkeypatch.setattr(gdrive_jsons_sync, "DATA_DIR", tmp_path)
    monkeypatch.setattr(gdrive_jsons_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_jsons_sync, "_get_service", lambda: mock_service)

    gdrive_jsons_sync.push_json_files()

    assert mock_service.upload_file.call_count == 2
    captured = capsys.readouterr()
    assert "All JSON configuration files uploaded successfully." in captured.out
    assert captured.err == ""


def test_push_json_files_zero_files(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Returns cleanly without logging upload success when no JSON files exist."""
    mock_service: MagicMock = MagicMock()

    monkeypatch.setattr(gdrive_jsons_sync, "DATA_DIR", tmp_path)
    monkeypatch.setattr(gdrive_jsons_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_jsons_sync, "_get_service", lambda: mock_service)

    gdrive_jsons_sync.push_json_files()

    mock_service.upload_file.assert_not_called()
    captured = capsys.readouterr()
    assert "No JSON files found in data directory to push." in captured.out
    assert "All JSON configuration files uploaded successfully." not in captured.out


def test_push_json_files_partial_failure_exits_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Tracks per-file failure, skips success log, and exits with code 1 on partial failure."""
    (tmp_path / "a.json").write_text("{}", encoding="utf-8")
    (tmp_path / "b.json").write_text("{}", encoding="utf-8")

    mock_service: MagicMock = MagicMock()
    mock_service.upload_file.side_effect = ["id-a", None]

    monkeypatch.setattr(gdrive_jsons_sync, "DATA_DIR", tmp_path)
    monkeypatch.setattr(gdrive_jsons_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_jsons_sync, "_get_service", lambda: mock_service)

    with pytest.raises(SystemExit) as exc_info:
        gdrive_jsons_sync.push_json_files()

    assert exc_info.value.code == 1
    assert mock_service.upload_file.call_count == 2
    captured = capsys.readouterr()
    assert "Failed to upload 'b.json' to Google Drive." in captured.err
    assert "1/2 JSON configuration file(s): b.json" in captured.err
    assert "All JSON configuration files uploaded successfully." not in captured.out


def test_push_json_files_full_failure_exits_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Logs errors for all failed files and exits with code 1 when every upload fails."""
    (tmp_path / "a.json").write_text("{}", encoding="utf-8")
    (tmp_path / "b.json").write_text("{}", encoding="utf-8")

    mock_service: MagicMock = MagicMock()
    mock_service.upload_file.return_value = None

    monkeypatch.setattr(gdrive_jsons_sync, "DATA_DIR", tmp_path)
    monkeypatch.setattr(gdrive_jsons_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_jsons_sync, "_get_service", lambda: mock_service)

    with pytest.raises(SystemExit) as exc_info:
        gdrive_jsons_sync.push_json_files()

    assert exc_info.value.code == 1
    assert mock_service.upload_file.call_count == 2
    captured = capsys.readouterr()
    assert "Failed to upload 'a.json' to Google Drive." in captured.err
    assert "Failed to upload 'b.json' to Google Drive." in captured.err
    assert "2/2 JSON configuration file(s): a.json, b.json" in captured.err
    assert "All JSON configuration files uploaded successfully." not in captured.out


def test_push_json_files_service_init_failure_exits_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Logs service init failure and exits with code 1 when _get_service() raises."""
    (tmp_path / "portfolio.json").write_text("{}", encoding="utf-8")

    def _failing_service() -> MagicMock:
        raise FileNotFoundError("Missing Google credentials file")

    monkeypatch.setattr(gdrive_jsons_sync, "DATA_DIR", tmp_path)
    monkeypatch.setattr(gdrive_jsons_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_jsons_sync, "_get_service", _failing_service)

    with pytest.raises(SystemExit) as exc_info:
        gdrive_jsons_sync.push_json_files()

    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "Failed to initialize Google Drive service" in captured.err
    assert "All JSON configuration files uploaded successfully." not in captured.out


def test_push_json_files_auth_failure_during_upload_exits_1_immediately(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Fails fast with exit code 1 when lazy Drive authentication raises GoogleAuthError."""
    (tmp_path / "a.json").write_text("{}", encoding="utf-8")
    (tmp_path / "b.json").write_text("{}", encoding="utf-8")

    mock_service: MagicMock = MagicMock()
    mock_service.upload_file.side_effect = GoogleAuthError("invalid_grant: Token revoked")

    monkeypatch.setattr(gdrive_jsons_sync, "DATA_DIR", tmp_path)
    monkeypatch.setattr(gdrive_jsons_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_jsons_sync, "_get_service", lambda: mock_service)

    with pytest.raises(SystemExit) as exc_info:
        gdrive_jsons_sync.push_json_files()

    assert exc_info.value.code == 1
    assert mock_service.upload_file.call_count == 1
    captured = capsys.readouterr()
    assert "authentication/service initialization failed" in captured.err
    assert "All JSON configuration files uploaded successfully." not in captured.out


def test_push_json_files_unexpected_exception_tracks_partial_failure_and_exits_1(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Handles unexpected per-file upload exception and exits with code 1."""
    (tmp_path / "a.json").write_text("{}", encoding="utf-8")
    (tmp_path / "b.json").write_text("{}", encoding="utf-8")

    mock_service: MagicMock = MagicMock()
    mock_service.upload_file.side_effect = [RuntimeError("Transient API failure"), "id-b"]

    monkeypatch.setattr(gdrive_jsons_sync, "DATA_DIR", tmp_path)
    monkeypatch.setattr(gdrive_jsons_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_jsons_sync, "_get_service", lambda: mock_service)

    with pytest.raises(SystemExit) as exc_info:
        gdrive_jsons_sync.push_json_files()

    assert exc_info.value.code == 1
    assert mock_service.upload_file.call_count == 2
    captured = capsys.readouterr()
    assert "Error uploading 'a.json' to Google Drive" in captured.err
    assert "1/2 JSON configuration file(s): a.json" in captured.err
    assert "All JSON configuration files uploaded successfully." not in captured.out


def test_main_propagates_exit_1_on_push_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifies CLI main() propagates exit code 1 for default and --push invocations."""
    (tmp_path / "a.json").write_text("{}", encoding="utf-8")
    mock_service: MagicMock = MagicMock()
    mock_service.upload_file.return_value = None

    monkeypatch.setattr(gdrive_jsons_sync, "DATA_DIR", tmp_path)
    monkeypatch.setattr(gdrive_jsons_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_jsons_sync, "_get_service", lambda: mock_service)

    for argv in ([], ["--push"]):
        with pytest.raises(SystemExit) as exc_info:
            gdrive_jsons_sync.main(argv)
        assert exc_info.value.code == 1


def test_pull_json_files_rejects_unsafe_filename_and_failed_download(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify pull_json_files skips traversal names and exits 1 on failed downloads."""
    mock_service: MagicMock = MagicMock()
    mock_service.list_files.return_value = [
        {"name": "../evil.json"},
        {"name": "portfolio.json"},
    ]
    mock_service.download_file.return_value = False

    monkeypatch.setattr(gdrive_jsons_sync, "DATA_DIR", tmp_path)
    monkeypatch.setattr(gdrive_jsons_sync, "settings", _make_settings(tmp_path))
    monkeypatch.setattr(gdrive_jsons_sync, "_get_service", lambda: mock_service)

    with pytest.raises(SystemExit) as exc_info:
        gdrive_jsons_sync.pull_json_files()

    assert exc_info.value.code == 1
    mock_service.download_file.assert_called_once_with(
        file_name="portfolio.json",
        destination_path=tmp_path / "portfolio.json",
        folder_id="folder-data-123",
    )


def test_get_service_resolves_dot_oauth_paths(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Falls back to default OAuth paths when settings contain '.' from blank env vars."""
    expected_creds: Path = tmp_path / "credentials" / "google" / "client_secret.json"
    expected_token: Path = tmp_path / "credentials" / "google" / "gdrive_token.json"

    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("CORE_LIB_CONFIG_DIR", raising=False)
    monkeypatch.delenv("GDRIVE_CREDENTIALS_PATH", raising=False)
    monkeypatch.delenv("GDRIVE_TOKEN_PATH", raising=False)
    monkeypatch.delenv("GDRIVE_ACCOUNT_SUBPATH", raising=False)

    dot_settings: SimpleNamespace = SimpleNamespace(
        gdrive_data_folder_id="folder-data-123",
        gdrive_credentials_file=Path("."),
        gdrive_token_file=Path("."),
    )
    mock_service: MagicMock = MagicMock()
    mock_cls: MagicMock = MagicMock(return_value=mock_service)

    monkeypatch.setattr(gdrive_jsons_sync, "settings", dot_settings)
    monkeypatch.setattr(gdrive_jsons_sync, "GDriveService", mock_cls)

    result = gdrive_jsons_sync._get_service()

    assert result is mock_service
    mock_cls.assert_called_once_with(
        credentials_path=expected_creds,
        token_path=expected_token,
        folder_id="folder-data-123",
    )
