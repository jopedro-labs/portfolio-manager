from __future__ import annotations

from pathlib import Path

import pytest
from config import (
    Settings,
    get_config_dir,
    get_credentials_dir,
    get_gemini_env_path,
    load_gemini_env,
)


def test_default_settings_values(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Verify default configurations match project specifications."""
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("MAX_COUNTRY_ALLOCATION_PCT", raising=False)
    monkeypatch.delenv("MAX_TECH_ALLOCATION_PCT", raising=False)
    monkeypatch.delenv("MAX_OTHER_SECTOR_ALLOCATION_PCT", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GDRIVE_CREDENTIALS_PATH", raising=False)
    monkeypatch.delenv("GDRIVE_CREDENTIALS_FILE", raising=False)
    monkeypatch.delenv("GDRIVE_TOKEN_PATH", raising=False)
    monkeypatch.delenv("GDRIVE_TOKEN_FILE", raising=False)

    gemini_env: Path = tmp_path / "credentials" / "gemini" / "api.env"
    gemini_env.parent.mkdir(parents=True, exist_ok=True)
    gemini_env.write_text(
        "GEMINI_API_KEY=default-key\nGEMINI_MODEL=gemini-default-model\n",
        encoding="utf-8",
    )

    settings: Settings = Settings(_env_file=None)
    assert get_config_dir() == tmp_path
    assert get_credentials_dir() == tmp_path / "credentials"
    assert settings.gemini_api_key == "default-key"
    assert settings.gemini_model == "gemini-default-model"
    assert settings.monthly_contribution == 300.0
    assert settings.inflation_rate == 0.02
    assert settings.finance_db_file.name == "finances.db"
    assert settings.max_country_allocation_pct == 60.0
    assert settings.max_tech_allocation_pct == 40.0
    assert settings.max_other_sector_allocation_pct == 25.0
    assert settings.max_company_allocation_pct == 15.0
    assert (
        settings.gdrive_credentials_file
        == tmp_path / "credentials" / "google" / "client_secret.json"
    )
    assert settings.gdrive_token_file == tmp_path / "credentials" / "google" / "gdrive_token.json"


def test_settings_custom_overrides(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Verify environment variable overrides for settings."""
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("MONTHLY_CONTRIBUTION", "500.0")
    monkeypatch.setenv("INFLATION_RATE", "0.025")
    custom_cred = tmp_path / "custom_cred.json"
    custom_token = tmp_path / "custom_token.json"
    monkeypatch.setenv("GDRIVE_CREDENTIALS_PATH", str(custom_cred))
    monkeypatch.setenv("GDRIVE_TOKEN_PATH", str(custom_token))

    gemini_env: Path = tmp_path / "credentials" / "gemini" / "api.env"
    gemini_env.parent.mkdir(parents=True, exist_ok=True)
    gemini_env.write_text(
        "GEMINI_API_KEY=env-file-key\nGEMINI_MODEL=gemini-from-file\n",
        encoding="utf-8",
    )

    settings: Settings = Settings(_env_file=None)
    assert settings.gemini_api_key == "env-file-key"
    assert settings.gemini_model == "gemini-from-file"
    assert settings.monthly_contribution == 500.0
    assert settings.inflation_rate == 0.025
    assert settings.gdrive_credentials_file == custom_cred
    assert settings.gdrive_token_file == custom_token


def test_folder_id_sanitization(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Verify Google Drive folder ID sanitization validator."""
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("GDRIVE_DATA_FOLDER_ID", "  test-folder-123  ")
    settings: Settings = Settings(
        _env_file=None,
        gemini_api_key="test-key",
        gemini_model="test-model",
    )
    assert settings.gdrive_data_folder_id == "test-folder-123"

    monkeypatch.setenv("GDRIVE_DATA_FOLDER_ID", "invalid'id")
    with pytest.raises(ValueError):
        Settings(
            _env_file=None,
            gemini_api_key="test-key",
            gemini_model="test-model",
        )


def test_ensure_directories(tmp_path: Path) -> None:
    """Verify runtime directory creation helper without secrets/."""
    test_db = tmp_path / "custom_data" / "finances.db"
    settings: Settings = Settings(
        _env_file=None,
        finance_db_file=test_db,
        gemini_api_key="test-key",
        gemini_model="test-model",
    )
    settings.ensure_directories()
    assert test_db.parent.exists()
    assert not (tmp_path / "secrets").exists()


def test_gemini_credentials_from_config_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify loading Gemini API key from CONFIG_DIR/credentials/gemini/api.env."""
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    gemini_env: Path = tmp_path / "credentials" / "gemini" / "api.env"
    gemini_env.parent.mkdir(parents=True, exist_ok=True)
    gemini_env.write_text(
        "GEMINI_API_KEY=test-gemini-key\nGEMINI_MODEL=gemini-custom\n",
        encoding="utf-8",
    )

    settings: Settings = Settings(_env_file=None)
    assert settings.gemini_api_key == "test-gemini-key"
    assert settings.gemini_model == "gemini-custom"


def test_gemini_missing_file_raises_filenotfound(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify FileNotFoundError is raised when credentials file does not exist."""
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    with pytest.raises(FileNotFoundError, match="Gemini credentials file not found"):
        Settings(_env_file=None)

    with pytest.raises(FileNotFoundError, match="Gemini credentials file not found"):
        load_gemini_env()


def test_gemini_missing_or_empty_key_raises_valueerror(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify ValueError is raised when GEMINI_API_KEY is missing or empty."""
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    gemini_env: Path = tmp_path / "credentials" / "gemini" / "api.env"
    gemini_env.parent.mkdir(parents=True, exist_ok=True)

    gemini_env.write_text("GEMINI_MODEL=gemini-custom\n", encoding="utf-8")
    with pytest.raises(ValueError, match="GEMINI_API_KEY is missing or empty"):
        Settings(_env_file=None)

    gemini_env.write_text(
        "GEMINI_API_KEY=   \nGEMINI_MODEL=gemini-custom\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="GEMINI_API_KEY is missing or empty"):
        Settings(_env_file=None)


def test_gemini_missing_or_empty_model_raises_valueerror(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify ValueError is raised when GEMINI_MODEL is missing or empty."""
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    gemini_env: Path = tmp_path / "credentials" / "gemini" / "api.env"
    gemini_env.parent.mkdir(parents=True, exist_ok=True)

    gemini_env.write_text("GEMINI_API_KEY=test-key\n", encoding="utf-8")
    with pytest.raises(ValueError, match="GEMINI_MODEL is missing or empty"):
        Settings(_env_file=None)

    gemini_env.write_text(
        "GEMINI_API_KEY=test-key\nGEMINI_MODEL=   \n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="GEMINI_MODEL is missing or empty"):
        Settings(_env_file=None)


def test_gemini_no_fallback_to_process_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify no fallback to process environment variables when api.env is missing."""
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    monkeypatch.setenv("GEMINI_API_KEY", "env-key")
    monkeypatch.setenv("GEMINI_MODEL", "env-model")
    with pytest.raises(FileNotFoundError):
        Settings(_env_file=None)


def test_gemini_empty_values_in_settings_validation_raise_valueerror() -> None:
    """Verify field validators prevent empty strings when injected manually."""
    with pytest.raises(ValueError, match="Gemini configuration value cannot be empty"):
        Settings(_env_file=None, gemini_api_key="  ", gemini_model="model")

    with pytest.raises(ValueError, match="Gemini configuration value cannot be empty"):
        Settings(_env_file=None, gemini_api_key="key", gemini_model="")


def test_get_gemini_env_path_custom_env_var(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify get_gemini_env_path honors GEMINI_ENV_PATH when explicitly provided."""
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    custom_abs_path: Path = tmp_path / "custom_gemini.env"
    monkeypatch.setenv("GEMINI_ENV_PATH", str(custom_abs_path))
    assert get_gemini_env_path() == custom_abs_path

    custom_rel_path = "custom_dir/custom.env"
    monkeypatch.setenv("GEMINI_ENV_PATH", custom_rel_path)
    assert get_gemini_env_path() == tmp_path / custom_rel_path


def test_settings_loads_default_model_config_env_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify Settings() loads model_config env_file when _env_file is not explicitly passed."""
    monkeypatch.delenv("MONTHLY_CONTRIBUTION", raising=False)
    monkeypatch.delenv("GDRIVE_REPORTS_FOLDER_ID", raising=False)
    monkeypatch.delenv("GDRIVE_XTB_OPEN_POSITIONS_FOLDER_ID", raising=False)

    temp_env: Path = tmp_path / ".env"
    temp_env.write_text(
        "MONTHLY_CONTRIBUTION=450.0\nGDRIVE_XTB_OPEN_POSITIONS_FOLDER_ID=  xtb-folder-789  \n",
        encoding="utf-8",
    )
    monkeypatch.setitem(Settings.model_config, "env_file", temp_env)

    settings: Settings = Settings(gemini_api_key="test-key", gemini_model="test-model")
    assert settings.monthly_contribution == 450.0
    assert settings.gdrive_reports_folder_id is None
    assert settings.gdrive_xtb_open_positions_folder_id == "xtb-folder-789"


def test_gdrive_xtb_folder_id_sanitization_rejects_invalid(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify gdrive_xtb_open_positions_folder_id is validated by validate_folder_ids."""
    monkeypatch.setenv("GDRIVE_XTB_OPEN_POSITIONS_FOLDER_ID", "invalid'xtb")
    with pytest.raises(ValueError):
        Settings(_env_file=None, gemini_api_key="test-key", gemini_model="test-model")


def test_settings_blank_and_dot_gdrive_oauth_paths_fall_back_to_defaults(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Verify blank or '.' OAuth env paths normalize to default CONFIG_DIR paths."""
    monkeypatch.setenv("CONFIG_DIR", str(tmp_path))
    monkeypatch.delenv("CORE_LIB_CONFIG_DIR", raising=False)
    monkeypatch.delenv("GDRIVE_CREDENTIALS_PATH", raising=False)
    monkeypatch.delenv("GDRIVE_CREDENTIALS_FILE", raising=False)
    monkeypatch.delenv("GDRIVE_TOKEN_PATH", raising=False)
    monkeypatch.delenv("GDRIVE_TOKEN_FILE", raising=False)
    monkeypatch.delenv("GDRIVE_ACCOUNT_SUBPATH", raising=False)

    expected_creds: Path = tmp_path / "credentials" / "google" / "client_secret.json"
    expected_token: Path = tmp_path / "credentials" / "google" / "gdrive_token.json"

    temp_env: Path = tmp_path / ".env"
    temp_env.write_text(
        "GDRIVE_CREDENTIALS_PATH=\nGDRIVE_TOKEN_PATH=\n",
        encoding="utf-8",
    )
    settings_from_env: Settings = Settings(
        _env_file=temp_env,
        gemini_api_key="test-key",
        gemini_model="test-model",
    )
    assert settings_from_env.gdrive_credentials_file == expected_creds
    assert settings_from_env.gdrive_token_file == expected_token

    settings_from_dot: Settings = Settings(
        _env_file=None,
        gemini_api_key="test-key",
        gemini_model="test-model",
        gdrive_credentials_file=Path("."),
        gdrive_token_file=Path("."),
    )
    assert settings_from_dot.gdrive_credentials_file == expected_creds
    assert settings_from_dot.gdrive_token_file == expected_token
