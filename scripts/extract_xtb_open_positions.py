"""Script for extracting structured financial data from broker screenshots using Gemini Vision API.

Reads the source image from the local snapshots/ directory (or pulls it from Google Drive).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from config import (
    SNAPSHOTS_DIR,
    get_gdrive_credentials_path,
    get_gdrive_token_path,
    get_settings,
)
from core.exceptions import GeminiParsingError
from core_services.gdrive.gdrive_auth import GoogleAuthError
from core_services.gdrive.gdrive_service import GDriveService
from core_services.logger import logger
from google import genai
from google.genai import types

settings = get_settings()
ROOT_DIR: Path = Path(__file__).resolve().parent.parent

DEFAULT_SCREENSHOT_NAME: str = "xtb_screenshot.png"
LOCAL_SCREENSHOT_PATH: Path = SNAPSHOTS_DIR / DEFAULT_SCREENSHOT_NAME
SUPPORTED_IMAGE_MIME_TYPES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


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


def infer_image_mime_type(image_path: Path) -> str:
    """Return the MIME type for a supported screenshot image extension.

    Args:
        image_path: Path to the screenshot file.

    Returns:
        MIME type string (``image/png`` or ``image/jpeg``).

    Raises:
        ValueError: If the file extension is not a supported screenshot format.
    """
    suffix: str = image_path.suffix.lower()
    mime_type: str | None = SUPPORTED_IMAGE_MIME_TYPES.get(suffix)
    if mime_type is None:
        supported: str = ", ".join(sorted(SUPPORTED_IMAGE_MIME_TYPES))
        raise ValueError(
            f"Unsupported screenshot format '{suffix}' for '{image_path.name}'. "
            f"Supported extensions: {supported}."
        )
    return mime_type


def get_screenshot_path(
    screenshot: str | Path | None = None,
    snapshots_dir: Path | None = None,
) -> Path:
    """Return the path to the XTB screenshot in snapshots/, exiting if not found.

    Resolution order when ``screenshot`` is omitted:
    1. ``<snapshots_dir>/xtb_screenshot.png`` if present.
    2. Most recently modified supported image (``.png``, ``.jpg``, ``.jpeg``) in ``snapshots_dir``.

    Args:
        screenshot: Optional explicit file path or filename inside ``snapshots_dir``.
        snapshots_dir: Optional directory override (defaults to ``config.SNAPSHOTS_DIR``).

    Returns:
        Resolved path to an existing screenshot file.
    """
    target_dir: Path = snapshots_dir if snapshots_dir is not None else SNAPSHOTS_DIR
    if screenshot is not None and str(screenshot).strip():
        candidate: Path = Path(screenshot)
        if not candidate.is_absolute() and candidate.parent == Path("."):
            candidate = target_dir / candidate.name
        if not candidate.is_file():
            logger.error(
                f"[extract with gemini] Screenshot not found at '{candidate}'. "
                "Place the XTB screenshot in snapshots/ or pass --screenshot."
            )
            sys.exit(1)
        logger.info(f"[extract with gemini] Using screenshot: '{candidate}'")
        return candidate

    default_path: Path = target_dir / DEFAULT_SCREENSHOT_NAME
    if default_path.is_file():
        logger.info(f"[extract with gemini] Using local screenshot: '{default_path}'")
        return default_path

    if target_dir.is_dir():
        candidates: list[Path] = [
            p
            for p in target_dir.iterdir()
            if p.is_file() and p.suffix.lower() in SUPPORTED_IMAGE_MIME_TYPES
        ]
        if candidates:
            latest: Path = max(candidates, key=lambda p: (p.stat().st_mtime, p.name))
            logger.info(f"[extract with gemini] Using latest local screenshot: '{latest}'")
            return latest

    logger.error(
        f"[extract with gemini] No screenshot found in '{target_dir}'. "
        "Place xtb_screenshot.png (or a .png/.jpg/.jpeg image) in snapshots/ "
        "before running make snapshot."
    )
    sys.exit(1)


def pull_screenshot_from_gdrive(
    filename: str | None = None,
    snapshots_dir: Path | None = None,
) -> Path:
    """Download a broker screenshot from Google Drive into snapshots/ (fail-closed).

    Uses ``GDRIVE_XTB_OPEN_POSITIONS_FOLDER_ID`` when configured, falling back to
    ``GDRIVE_SNAPSHOTS_FOLDER_ID``. Exits with status code ``1`` on missing folder ID,
    authentication/service error, missing remote image, or failed download.

    Args:
        filename: Optional explicit remote filename. When omitted, selects the latest
            supported image (``.png``, ``.jpg``, ``.jpeg``) by ``modifiedTime`` and name.
        snapshots_dir: Optional local destination directory (defaults to ``SNAPSHOTS_DIR``).

    Returns:
        Path to the downloaded local screenshot file.
    """
    target_dir: Path = snapshots_dir if snapshots_dir is not None else SNAPSHOTS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    folder_id: str | None = (
        settings.gdrive_xtb_open_positions_folder_id or settings.gdrive_snapshots_folder_id
    )
    if not folder_id:
        logger.error(
            "[extract with gemini] Neither GDRIVE_XTB_OPEN_POSITIONS_FOLDER_ID nor "
            "GDRIVE_SNAPSHOTS_FOLDER_ID is configured."
        )
        sys.exit(1)

    credentials_path: Path = _resolve_oauth_path(
        settings.gdrive_credentials_file,
        get_gdrive_credentials_path,
    )
    token_path: Path = _resolve_oauth_path(
        settings.gdrive_token_file,
        get_gdrive_token_path,
    )

    try:
        service: GDriveService = GDriveService(
            credentials_path=credentials_path,
            token_path=token_path,
            folder_id=folder_id,
        )
    except Exception as exc:
        logger.error(f"[extract with gemini] Failed to initialize Google Drive service: {exc}")
        sys.exit(1)

    selected_name: str
    if filename is not None and filename.strip():
        raw_name: str = filename.strip()
        safe_name: str = Path(raw_name).name
        if not safe_name or safe_name != raw_name or safe_name.startswith("."):
            logger.error(f"[extract with gemini] Unsafe screenshot filename: '{raw_name}'")
            sys.exit(1)
        infer_image_mime_type(Path(safe_name))
        selected_name = safe_name
    else:
        try:
            remote_files: list[dict[str, Any]] = service.list_files(folder_id=folder_id)
        except (GoogleAuthError, Exception) as exc:
            logger.error(f"[extract with gemini] Failed to list remote screenshots: {exc}")
            sys.exit(1)

        image_remotes: list[dict[str, Any]] = [
            f
            for f in remote_files
            if Path(str(f.get("name", ""))).suffix.lower() in SUPPORTED_IMAGE_MIME_TYPES
        ]
        if not image_remotes:
            logger.error(
                "[extract with gemini] No supported screenshot (.png/.jpg/.jpeg) found "
                f"in Google Drive folder '{folder_id}'."
            )
            sys.exit(1)

        latest_meta: dict[str, Any] = max(
            image_remotes,
            key=lambda f: (str(f.get("modifiedTime", "")), str(f.get("name", ""))),
        )
        raw_latest: str = str(latest_meta.get("name", ""))
        safe_latest: str = Path(raw_latest).name
        if not safe_latest or safe_latest != raw_latest or safe_latest.startswith("."):
            logger.error(f"[extract with gemini] Unsafe remote screenshot name: '{raw_latest}'")
            sys.exit(1)
        selected_name = safe_latest

    destination: Path = target_dir / selected_name
    logger.info(
        f"[extract with gemini] Downloading screenshot '{selected_name}' to '{destination}'..."
    )
    try:
        downloaded: bool = service.download_file(
            file_name=selected_name,
            destination_path=destination,
            folder_id=folder_id,
        )
    except (GoogleAuthError, FileNotFoundError) as exc:
        logger.error(
            "[extract with gemini] Google Drive authentication failed while downloading "
            f"'{selected_name}': {exc}"
        )
        sys.exit(1)
    except Exception as exc:
        logger.error(f"[extract with gemini] Error downloading screenshot '{selected_name}': {exc}")
        sys.exit(1)

    if not downloaded or not destination.is_file():
        logger.error(
            f"[extract with gemini] Failed to download screenshot '{selected_name}' "
            "from Google Drive."
        )
        sys.exit(1)

    logger.success(f"[extract with gemini] Downloaded screenshot to '{destination}'.")
    return destination


def extract_data_from_screenshot(image_path: Path) -> dict[str, Any]:
    """Sends a broker screenshot to the Gemini Vision model and extracts portfolio positions,

    returning a structured dictionary matching the snapshot schema.
    """
    if not image_path.exists():
        raise FileNotFoundError(f"[extract with gemini] Image not found at {image_path.absolute()}")

    api_key = settings.gemini_api_key
    if not api_key:
        raise ValueError(
            "[extract with gemini] GEMINI_API_KEY is not configured in environment or .env."
        )

    portfolio_path = ROOT_DIR / "data" / "portfolio.json"
    portfolio_json = portfolio_path.read_text(encoding="utf-8") if portfolio_path.exists() else "{}"

    logger.info(
        f"[extract with gemini] Initializing Gemini client to process '{image_path.name}'..."
    )
    client = genai.Client(api_key=api_key)

    prompt = f"""You are a financial data extractor. Analyze this XTB broker screenshot showing open positions.

Use the portfolio reference below to match each visible position by its display name (xtb_name field)
and enrich with the correct yahoo_ticker, isin, asset_type, and native_currency.

PORTFOLIO REFERENCE:
{portfolio_json}

EXTRACTION RULES:
- Read every row in the open positions table
- Match each row to the portfolio reference using the asset name visible in the screenshot
- For each position extract:
  - xtb_name: the name exactly as displayed in XTB
  - yahoo_ticker: from portfolio reference
  - isin: from portfolio reference
  - asset_type: STOCK or ETF (from portfolio reference)
  - currency: native_currency from portfolio reference (USD, EUR, or DKK)
  - quantity: number of units held (read from screenshot)
  - average_buy_price_<currency>: average buy price in native currency (use currency suffix, e.g. average_buy_price_usd)
  - market_price_<currency>: current market price in native currency (use currency suffix)
  - market_value_eur: total value in EUR as shown in the "Value" column (sovereign — do not recalculate)
  - net_profit_eur: unrealised P&L in EUR as shown in the "Net Profit" column (sovereign — do not recalculate)
- Capture summary metrics from the header if visible: "account_equity_eur" (My Trades Value / Equity) and "free_funds_eur" (Free funds / uninvested cash)
- Capture the EUR/USD exchange rate if visible in the screenshot; set null if not visible
- Today's date in YYYY-MM-DD format and current UTC timestamp

Return ONLY valid JSON, no markdown, no explanation:

{{
  "date": "YYYY-MM-DD",
  "timestamp": "YYYY-MM-DDTHH:MM:SSZ",
  "account_equity_eur": 3590.48,
  "free_funds_eur": 281.93,
  "currencies_rate": {{"EURUSD": 1.05}},
  "holdings": [
    {{
      "xtb_name": "Core MSCI World",
      "yahoo_ticker": "EUNL.DE",
      "isin": "IE00B4L5Y983",
      "asset_type": "ETF",
      "currency": "EUR",
      "quantity": 7,
      "average_buy_price_eur": 130.995,
      "market_price_eur": 129.475,
      "market_value_eur": 906.33,
      "net_profit_eur": -10.64
    }}
  ]
}}"""

    try:
        mime_type: str = infer_image_mime_type(image_path)
        with image_path.open("rb") as f:
            image_bytes = f.read()

        response = client.models.generate_content(
            model=settings.gemini_model,
            contents=[
                types.Part.from_bytes(data=image_bytes, mime_type=mime_type),
                prompt,
            ],
        )

        text_output = response.text
        if not text_output:
            raise GeminiParsingError(
                "[extract with gemini] Received empty response from Gemini API."
            )

        cleaned_text = text_output.strip()
        if cleaned_text.startswith("```json"):
            cleaned_text = cleaned_text[7:]
        if cleaned_text.startswith("```"):
            cleaned_text = cleaned_text[3:]
        if cleaned_text.endswith("```"):
            cleaned_text = cleaned_text[:-3]
        cleaned_text = cleaned_text.strip()

        raw_data: Any = json.loads(cleaned_text)
        parsed_data: dict[str, Any] = dict(raw_data) if isinstance(raw_data, dict) else {}

        logger.success(
            f"[extract with gemini] Successfully extracted and parsed data from '{image_path.name}'."
        )
        return parsed_data

    except Exception as e:
        logger.error(f"[extract with gemini] Error during Gemini Vision extraction: {e}")
        raise GeminiParsingError(f"Failed to parse screenshot: {e}") from e


def main(argv: Sequence[str] | None = None) -> None:
    """CLI entry point for standalone Gemini screenshot extraction."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Extract XTB open positions from a screenshot in snapshots/."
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
    args: argparse.Namespace = parser.parse_args(argv)
    try:
        if args.pull_screenshot:
            target_image: Path = pull_screenshot_from_gdrive(filename=args.screenshot)
        else:
            target_image = get_screenshot_path(screenshot=args.screenshot)
        result = extract_data_from_screenshot(target_image)
        print(json.dumps(result, indent=2))
    except Exception as exc:
        logger.error(f"[extract with gemini] Execution failed: {exc}")
        sys.exit(1)


if __name__ == "__main__":
    main()
