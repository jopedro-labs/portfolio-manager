"""Script for synchronizing the local SQLite database (finances.db) with Google Drive storage."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

# Ensure root directory is in pythonpath
_ROOT_DIR: Path = Path(__file__).resolve().parent.parent
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from config import (  # noqa: E402
    get_gdrive_credentials_path,
    get_gdrive_token_path,
    get_settings,
)
from core_services.gdrive.gdrive_auth import GoogleAuthError  # noqa: E402
from core_services.gdrive.gdrive_service import GDriveService  # noqa: E402
from core_services.logger import logger  # noqa: E402
from infra.database.connection import DEFAULT_DB_PATH  # noqa: E402

settings = get_settings()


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


def sync_database_to_gdrive() -> None:
    """Uploads or updates the local finances.db database file in Google Drive.

    Exits with status code ``1`` if Google Drive service initialization fails,
    authentication fails, or uploading the database fails or returns ``None``.
    """
    folder_id: str | None = settings.gdrive_database_folder_id
    db_path: Path = Path(getattr(settings, "finance_db_file", DEFAULT_DB_PATH))

    if not folder_id:
        logger.error("[gdrive db sync] GDRIVE_DATABASE_FOLDER_ID is not configured.")
        sys.exit(1)

    if not db_path.exists():
        logger.warning(
            f"[gdrive db sync] Local database not found at {db_path.absolute()}. Nothing to sync."
        )
        return

    credentials_path: Path = _resolve_oauth_path(
        settings.gdrive_credentials_file,
        get_gdrive_credentials_path,
    )
    token_path: Path = _resolve_oauth_path(
        settings.gdrive_token_file,
        get_gdrive_token_path,
    )
    logger.info(f"[gdrive db sync] Connecting to Google Drive (Folder ID: {folder_id})...")
    try:
        service: GDriveService = GDriveService(
            credentials_path=credentials_path,
            token_path=token_path,
            folder_id=folder_id,
        )
    except Exception as exc:
        logger.error(f"[gdrive db sync] Failed to initialize Google Drive service: {exc}")
        sys.exit(1)

    logger.info(f"[gdrive db sync] Uploading/updating database '{db_path.name}' on Google Drive...")
    try:
        file_id: str | None = service.upload_file(db_path, overwrite=True)
    except (GoogleAuthError, FileNotFoundError) as exc:
        logger.error(
            "[gdrive db sync] Google Drive authentication/service initialization "
            f"failed while uploading '{db_path.name}': {exc}"
        )
        sys.exit(1)
    except Exception as exc:
        logger.error(
            f"[gdrive db sync] Error uploading database '{db_path.name}' to Google Drive: {exc}"
        )
        sys.exit(1)

    if file_id:
        logger.success("[gdrive db sync] Database successfully synchronized with Google Drive.")
    else:
        logger.error("[gdrive db sync] Failed to upload database to Google Drive.")
        sys.exit(1)


def pull_database_from_gdrive(allow_missing: bool = False) -> None:
    """Download the latest finances.db from Google Drive to the local path.

    Fails closed (exits with status code ``1``) if service initialization fails,
    authentication fails, or the download fails/returns ``False`` unless
    ``allow_missing`` is explicitly set to ``True``.

    Args:
        allow_missing: When ``True``, allows continuing with a fresh local state if
            the remote database is not downloaded. Defaults to ``False``.
    """
    folder_id: str | None = settings.gdrive_database_folder_id
    db_path: Path = Path(getattr(settings, "finance_db_file", DEFAULT_DB_PATH))

    if not folder_id:
        logger.error("[gdrive db sync] GDRIVE_DATABASE_FOLDER_ID is not configured.")
        sys.exit(1)

    credentials_path: Path = _resolve_oauth_path(
        settings.gdrive_credentials_file,
        get_gdrive_credentials_path,
    )
    token_path: Path = _resolve_oauth_path(
        settings.gdrive_token_file,
        get_gdrive_token_path,
    )
    logger.info(f"[gdrive db sync] Connecting to Google Drive (Folder ID: {folder_id})...")
    try:
        service: GDriveService = GDriveService(
            credentials_path=credentials_path,
            token_path=token_path,
            folder_id=folder_id,
        )
    except Exception as exc:
        logger.error(f"[gdrive db sync] Failed to initialize Google Drive service: {exc}")
        sys.exit(1)

    logger.info(f"[gdrive db sync] Downloading '{db_path.name}' from Google Drive...")
    try:
        success: bool = service.download_file(file_name=db_path.name, destination_path=db_path)
    except (GoogleAuthError, FileNotFoundError) as exc:
        logger.error(
            "[gdrive db sync] Google Drive authentication/service initialization "
            f"failed while downloading '{db_path.name}': {exc}"
        )
        sys.exit(1)
    except Exception as exc:
        logger.error(
            f"[gdrive db sync] Error downloading database '{db_path.name}' from Google Drive: {exc}"
        )
        sys.exit(1)

    if success:
        logger.success(f"[gdrive db sync] Database downloaded to '{db_path}'.")
    elif allow_missing:
        logger.warning(
            "[gdrive db sync] Database not found on Google Drive — starting fresh from local state."
        )
    else:
        logger.error(
            f"[gdrive db sync] Failed to download '{db_path.name}' from Google Drive "
            "(pass --allow-missing to explicitly allow starting fresh)."
        )
        sys.exit(1)


def main(argv: Sequence[str] | None = None) -> None:
    """CLI entrypoint for synchronizing finances.db with Google Drive."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Sync finances.db with Google Drive (upload by default)."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--pull",
        action="store_true",
        help="Download the database from Google Drive instead of uploading.",
    )
    group.add_argument(
        "--push",
        action="store_true",
        help="Upload the local database to Google Drive (default behaviour).",
    )
    parser.add_argument(
        "--allow-missing",
        action="store_true",
        help="With --pull, allow starting fresh if the remote database cannot be downloaded.",
    )
    args: argparse.Namespace = parser.parse_args(argv)

    if args.pull:
        pull_database_from_gdrive(allow_missing=args.allow_missing)
    else:
        sync_database_to_gdrive()


if __name__ == "__main__":
    main()
