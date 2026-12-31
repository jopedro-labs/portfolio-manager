"""
Centralised configuration via pydantic-settings.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

from core_services.config import (
    get_config_dir,
    get_credentials_dir,
    get_gdrive_credentials_path,
    get_gdrive_token_path,
)
from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.sources import ENV_FILE_SENTINEL, DotenvType

__all__ = [
    "AGENTS_DIR",
    "DATA_DIR",
    "ETF_CACHE_FILE",
    "GEMINI_DIR",
    "INFRA_DIR",
    "INPUT_DIR",
    "REPORTS_DIR",
    "ROOT_DIR",
    "SCRIPTS_DIR",
    "SNAPSHOTS_DIR",
    "Settings",
    "get_config_dir",
    "get_credentials_dir",
    "get_gdrive_credentials_path",
    "get_gdrive_token_path",
    "get_gemini_env_path",
    "get_settings",
    "load_gemini_env",
]

ROOT_DIR: Path = Path(__file__).resolve().parent
GEMINI_DIR: Path = ROOT_DIR / ".gemini"
AGENTS_DIR: Path = GEMINI_DIR / "agents"
DATA_DIR: Path = ROOT_DIR / "data"
SNAPSHOTS_DIR: Path = ROOT_DIR / "snapshots"
REPORTS_DIR: Path = ROOT_DIR / "reports"
INFRA_DIR: Path = ROOT_DIR / "infra"
INPUT_DIR: Path = ROOT_DIR / "input"
SCRIPTS_DIR: Path = ROOT_DIR / "scripts"
ETF_CACHE_FILE: Path = DATA_DIR / "etf_cache.json"


def _resolve_oauth_path(
    configured_path: Any,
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


def get_gemini_env_path() -> Path:
    """Return the resolved path to the Gemini API environment credentials file.

    Resolves GEMINI_ENV_PATH relative to CONFIG_DIR (or as an absolute path),
    defaulting to ${CONFIG_DIR}/credentials/gemini/api.env.
    """
    explicit: str | None = os.getenv("GEMINI_ENV_PATH")
    if explicit:
        path: Path = Path(explicit).expanduser()
        if not path.is_absolute():
            return Path(get_config_dir()) / path
        return path
    return Path(get_credentials_dir()) / "gemini" / "api.env"


def load_gemini_env(env_path: Path | None = None) -> tuple[str, str]:
    """Load GEMINI_API_KEY and GEMINI_MODEL strictly from the gemini api.env file.

    Args:
        env_path: Optional explicit path to the env file. If omitted,
            resolves via get_gemini_env_path().

    Returns:
        tuple[str, str]: A tuple of (gemini_api_key, gemini_model).

    Raises:
        FileNotFoundError: If the credentials file does not exist.
        ValueError: If GEMINI_API_KEY or GEMINI_MODEL is missing or empty.
    """
    path: Path = env_path if env_path is not None else get_gemini_env_path()
    if not path.is_file():
        raise FileNotFoundError(f"Gemini credentials file not found at '{path}'.")

    content: str = path.read_text(encoding="utf-8")
    env_vars: dict[str, str] = {}
    for raw_line in content.splitlines():
        line: str = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        if "=" in line:
            key, val = line.split("=", 1)
            clean_key: str = key.strip()
            clean_val: str = val.strip()
            if (clean_val.startswith('"') and clean_val.endswith('"')) or (
                clean_val.startswith("'") and clean_val.endswith("'")
            ):
                clean_val = clean_val[1:-1]
            env_vars[clean_key] = clean_val

    api_key: str | None = env_vars.get("GEMINI_API_KEY")
    if not api_key or not api_key.strip():
        raise ValueError(f"GEMINI_API_KEY is missing or empty in '{path}'.")

    model: str | None = env_vars.get("GEMINI_MODEL")
    if not model or not model.strip():
        raise ValueError(f"GEMINI_MODEL is missing or empty in '{path}'.")

    return api_key.strip(), model.strip()


class Settings(BaseSettings):
    """Application settings loaded from `.env`, environment variables, and external credentials."""

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env" if (ROOT_DIR / ".env").is_file() else None,
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    def __init__(
        self,
        _env_file: DotenvType | None = ENV_FILE_SENTINEL,
        **values: Any,
    ) -> None:
        if "gemini_api_key" not in values and "GEMINI_API_KEY" in values:
            values["gemini_api_key"] = values.pop("GEMINI_API_KEY")
        if "gemini_model" not in values and "GEMINI_MODEL" in values:
            values["gemini_model"] = values.pop("GEMINI_MODEL")

        if "gemini_api_key" not in values or "gemini_model" not in values:
            resolved_key, resolved_model = load_gemini_env()
            if "gemini_api_key" not in values:
                values["gemini_api_key"] = resolved_key
            if "gemini_model" not in values:
                values["gemini_model"] = resolved_model
        super().__init__(_env_file=_env_file, **values)

    gemini_api_key: str = Field(
        description="Gemini API authentication key loaded strictly from api.env"
    )
    gemini_model: str = Field(description="Gemini model identifier loaded strictly from api.env")

    @field_validator("gemini_api_key", "gemini_model")
    @classmethod
    def validate_gemini_not_empty(cls, v: str) -> str:
        """Ensure Gemini configuration values are non-empty and trimmed."""
        if not v or not v.strip():
            raise ValueError("Gemini configuration value cannot be empty.")
        return v.strip()

    # Database Configuration
    finance_db_file: Path = Field(default=DATA_DIR / "finances.db", alias="FINANCE_DB_FILE")

    gdrive_credentials_file: Path = Field(
        default_factory=get_gdrive_credentials_path,
        validation_alias=AliasChoices("GDRIVE_CREDENTIALS_PATH", "GDRIVE_CREDENTIALS_FILE"),
    )
    gdrive_token_file: Path = Field(
        default_factory=get_gdrive_token_path,
        validation_alias=AliasChoices("GDRIVE_TOKEN_PATH", "GDRIVE_TOKEN_FILE"),
    )
    gdrive_database_folder_id: str | None = Field(default=None, alias="GDRIVE_DATABASE_FOLDER_ID")
    gdrive_data_folder_id: str | None = Field(default=None, alias="GDRIVE_DATA_FOLDER_ID")
    gdrive_snapshots_folder_id: str | None = Field(default=None, alias="GDRIVE_SNAPSHOTS_FOLDER_ID")
    gdrive_xtb_open_positions_folder_id: str | None = Field(
        default=None, alias="GDRIVE_XTB_OPEN_POSITIONS_FOLDER_ID"
    )
    gdrive_reports_folder_id: str | None = Field(
        default=None,
        alias="GDRIVE_REPORTS_FOLDER_ID",
    )

    # Cache Settings
    etf_cache_ttl_days: int = Field(default=30, alias="ETF_CACHE_TTL_DAYS")
    stock_cache_ttl_days: int = Field(default=7, alias="STOCK_CACHE_TTL_DAYS")

    # Exposure Policy Limits
    max_country_allocation_pct: float = Field(default=60.0, alias="MAX_COUNTRY_ALLOCATION_PCT")
    max_tech_allocation_pct: float = Field(default=40.0, alias="MAX_TECH_ALLOCATION_PCT")
    max_other_sector_allocation_pct: float = Field(
        default=25.0, alias="MAX_OTHER_SECTOR_ALLOCATION_PCT"
    )
    max_company_allocation_pct: float = Field(default=15.0, alias="MAX_COMPANY_ALLOCATION_PCT")

    # Exposure Penalty Settings
    exposure_sector_penalty_weight: float = Field(
        default=0.30, alias="EXPOSURE_SECTOR_PENALTY_WEIGHT"
    )
    exposure_country_penalty_weight: float = Field(
        default=0.20, alias="EXPOSURE_COUNTRY_PENALTY_WEIGHT"
    )

    # Deterministic Scoring Weights — Stocks (Sum: 1.0)
    stock_weight_dip: float = Field(default=0.25, alias="STOCK_WEIGHT_DIP")
    stock_weight_forward_pe: float = Field(default=0.25, alias="STOCK_WEIGHT_FORWARD_PE")
    stock_weight_52w_range: float = Field(default=0.15, alias="STOCK_WEIGHT_52W_RANGE")
    stock_weight_allocation: float = Field(default=0.35, alias="STOCK_WEIGHT_ALLOCATION")

    # Deterministic Scoring Weights — ETFs (Sum: 1.0)
    etf_weight_dip: float = Field(default=0.30, alias="ETF_WEIGHT_DIP")
    etf_weight_ter: float = Field(default=0.20, alias="ETF_WEIGHT_TER")
    etf_weight_allocation: float = Field(default=0.50, alias="ETF_WEIGHT_ALLOCATION")

    # Scoring Calibration Parameters (rules.md)
    dip_min_pct: float = Field(default=5.0, alias="DIP_MIN_PCT")
    dip_max_pct: float = Field(default=20.0, alias="DIP_MAX_PCT")
    alloc_gap_max_pct: float = Field(default=10.0, alias="ALLOC_GAP_MAX_PCT")
    pe_growth_multiplier: float = Field(default=2.4, alias="PE_GROWTH_MULTIPLIER")
    pe_neutral_score: float = Field(default=0.60, alias="PE_NEUTRAL_SCORE")
    range_bottom_band: float = Field(default=0.30, alias="RANGE_BOTTOM_BAND")
    ter_low_pct: float = Field(default=0.10, alias="TER_LOW_PCT")
    ter_high_pct: float = Field(default=0.50, alias="TER_HIGH_PCT")
    alloc_gap_normalizer_pct: float = Field(default=15.0, alias="ALLOC_GAP_NORMALIZER_PCT")
    snapshot_freshness_hours: int = Field(default=48, alias="SNAPSHOT_FRESHNESS_HOURS")

    # Projections Settings
    monthly_contribution: float = Field(default=300.0, alias="MONTHLY_CONTRIBUTION")
    inflation_rate: float = Field(default=0.02, alias="INFLATION_RATE")

    @field_validator("gdrive_credentials_file", mode="before")
    @classmethod
    def validate_gdrive_credentials_file(cls, v: Any) -> Path:
        """Normalize blank or '.' OAuth credentials paths to the configured default."""
        return _resolve_oauth_path(v, get_gdrive_credentials_path)

    @field_validator("gdrive_token_file", mode="before")
    @classmethod
    def validate_gdrive_token_file(cls, v: Any) -> Path:
        """Normalize blank or '.' OAuth token paths to the configured default."""
        return _resolve_oauth_path(v, get_gdrive_token_path)

    @field_validator("monthly_contribution", mode="before")
    @classmethod
    def validate_monthly_contribution(cls, v: Any) -> float:
        """Coerce monthly contribution to float, defaulting blank values to 300.0."""
        if v is None or v == "":
            return 300.0
        return float(v)

    @field_validator("inflation_rate", mode="before")
    @classmethod
    def validate_inflation_rate(cls, v: Any) -> float:
        """Coerce annual inflation rate to float, defaulting blank values to 0.02."""
        if v is None or v == "":
            return 0.02
        return float(v)

    @field_validator(
        "gdrive_database_folder_id",
        "gdrive_data_folder_id",
        "gdrive_snapshots_folder_id",
        "gdrive_xtb_open_positions_folder_id",
        "gdrive_reports_folder_id",
    )
    @classmethod
    def validate_folder_ids(cls, v: str | None) -> str | None:
        """Sanitize and validate Google Drive folder identifiers, treating blanks as None."""
        if v is None or not v.strip():
            return None
        from core_services.gdrive.gdrive_helpers import sanitize_gdrive_folder_id

        result: str | None = sanitize_gdrive_folder_id(v)
        return result

    def ensure_directories(self) -> None:
        """Ensure essential project directories exist at runtime."""
        self.finance_db_file.parent.mkdir(parents=True, exist_ok=True)
        SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)
        INPUT_DIR.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    """
    Return a cached singleton instance of the application settings.
    """
    return Settings()
