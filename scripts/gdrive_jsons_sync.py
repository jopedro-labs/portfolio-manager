"""Script for synchronizing local JSON configuration and portfolio files with Google Drive."""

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
    DATA_DIR,
    get_gdrive_credentials_path,
    get_gdrive_token_path,
    get_settings,
)
from core_services.gdrive.gdrive_auth import GoogleAuthError  # noqa: E402
from core_services.gdrive.gdrive_service import GDriveService  # noqa: E402
from core_services.logger import logger  # noqa: E402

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


def _get_service() -> GDriveService:
    """Instantiates a GDriveService using centralized configuration."""
    folder_id: str | None = settings.gdrive_data_folder_id
    credentials_path: Path = _resolve_oauth_path(
        settings.gdrive_credentials_file,
        get_gdrive_credentials_path,
    )
    token_path: Path = _resolve_oauth_path(
        settings.gdrive_token_file,
        get_gdrive_token_path,
    )
    return GDriveService(
        credentials_path=credentials_path,
        token_path=token_path,
        folder_id=folder_id,
    )


def push_json_files() -> None:
    """Uploads local JSON cache and configuration files to Google Drive.

    If no ``*.json`` files exist in ``DATA_DIR``, logs an informational message
    and returns without error. Logs an explicit error for every failed upload
    and exits with status code ``1`` if Google Drive service initialization
    fails, authentication fails, or one or more file uploads fail.
    """
    folder_id: str | None = settings.gdrive_data_folder_id
    logger.info(
        "[gdrive jsons sync] Starting JSON configuration upload to "
        f"Google Drive folder: {folder_id}"
    )

    try:
        service: GDriveService = _get_service()
    except Exception as exc:
        logger.error(f"[gdrive jsons sync] Failed to initialize Google Drive service: {exc}")
        sys.exit(1)

    json_files: list[Path] = sorted(DATA_DIR.glob("*.json"))
    if not json_files:
        logger.info("[gdrive jsons sync] No JSON files found in data directory to push.")
        return

    failed_files: list[str] = []
    for json_file in json_files:
        logger.info(f"[gdrive jsons sync] Uploading configuration file: {json_file.name}")
        try:
            file_id: str | None = service.upload_file(json_file, overwrite=True)
        except (GoogleAuthError, FileNotFoundError) as exc:
            logger.error(
                "[gdrive jsons sync] Google Drive authentication/service initialization "
                f"failed while uploading '{json_file.name}': {exc}"
            )
            sys.exit(1)
        except Exception as exc:
            logger.error(
                f"[gdrive jsons sync] Error uploading '{json_file.name}' to Google Drive: {exc}"
            )
            failed_files.append(json_file.name)
            continue

        if not file_id:
            logger.error(
                f"[gdrive jsons sync] Failed to upload '{json_file.name}' to Google Drive."
            )
            failed_files.append(json_file.name)

    if failed_files:
        failed_summary: str = ", ".join(failed_files)
        logger.error(
            f"[gdrive jsons sync] Upload failed for {len(failed_files)}/{len(json_files)} "
            f"JSON configuration file(s): {failed_summary}."
        )
        sys.exit(1)

    logger.success("[gdrive jsons sync] All JSON configuration files uploaded successfully.")


def pull_json_files() -> None:
    """Downloads JSON configuration files from Google Drive to local data directory."""
    folder_id: str | None = settings.gdrive_data_folder_id
    logger.info(
        "[gdrive jsons sync] Starting JSON configuration pull from "
        f"Google Drive folder: {folder_id}"
    )

    service: GDriveService = _get_service()
    remote_files = service.list_files(folder_id=folder_id)

    json_remotes = [f for f in remote_files if f.get("name", "").endswith(".json")]
    if not json_remotes:
        logger.info("[gdrive jsons sync] No remote JSON files found on Google Drive to download.")
        return

    failed_files: list[str] = []
    for file_meta in json_remotes:
        raw_name: str = str(file_meta.get("name", ""))
        safe_name: str = Path(raw_name).name
        if not safe_name or safe_name != raw_name or safe_name.startswith("."):
            logger.warning(f"[gdrive jsons sync] Skipping unsafe remote filename: '{raw_name}'")
            failed_files.append(raw_name)
            continue

        destination_path: Path = DATA_DIR / safe_name
        logger.info(f"[gdrive jsons sync] Downloading remote JSON configuration: {safe_name}")
        downloaded: bool = service.download_file(
            file_name=raw_name, destination_path=destination_path, folder_id=folder_id
        )
        if not downloaded:
            logger.error(f"[gdrive jsons sync] Failed to download '{safe_name}' from Google Drive.")
            failed_files.append(safe_name)

    if failed_files:
        failed_summary: str = ", ".join(failed_files)
        logger.error(
            f"[gdrive jsons sync] Download failed for {len(failed_files)}/{len(json_remotes)} "
            f"JSON configuration file(s): {failed_summary}."
        )
        sys.exit(1)

    logger.success("[gdrive jsons sync] All JSON configuration files downloaded successfully.")


def main(argv: Sequence[str] | None = None) -> None:
    """CLI entrypoint for synchronizing JSON configuration files with Google Drive."""
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Sync JSON configuration files with Google Drive (upload by default)."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--pull",
        action="store_true",
        help="Download JSON configuration files from Google Drive.",
    )
    group.add_argument(
        "--push",
        action="store_true",
        help="Upload local JSON configuration files to Google Drive (default behavior).",
    )
    args: argparse.Namespace = parser.parse_args(argv)

    if args.pull:
        pull_json_files()
    else:
        push_json_files()


if __name__ == "__main__":
    main()
