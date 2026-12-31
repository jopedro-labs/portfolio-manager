"""Script for uploading generated portfolio Markdown reports to Google Drive."""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure root directory is in pythonpath
_ROOT_DIR = Path(__file__).resolve().parent.parent
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from config import REPORTS_DIR, get_settings  # noqa: E402
from core_services.gdrive.gdrive_service import GDriveService  # noqa: E402
from core_services.logger import logger  # noqa: E402

EXPECTED_REPORTS: tuple[str, ...] = (
    "quality_report.md",
    "analysis_report.md",
    "dashboard_report.md",
    "projections_report.md",
    "decision_report.md",
)


def push_reports_to_gdrive() -> int:
    """Validate expected reports, log warnings for missing ones, and overwrite on Drive."""
    settings = get_settings()
    folder_id: str | None = settings.gdrive_reports_folder_id

    if not folder_id:
        logger.error("[gdrive reports sync] GDRIVE_REPORTS_FOLDER_ID is not configured.")
        return 1

    if not REPORTS_DIR.is_dir():
        logger.error(f"[gdrive reports sync] Reports directory not found: {REPORTS_DIR}")
        return 1

    present_files: list[Path] = []
    for filename in EXPECTED_REPORTS:
        candidate: Path = REPORTS_DIR / filename
        if not candidate.is_file() or candidate.stat().st_size == 0:
            logger.warning(
                f"[gdrive reports sync] Expected report missing or empty, skipping: {candidate}"
            )
        else:
            present_files.append(candidate)

    for extra_file in sorted(REPORTS_DIR.iterdir()):
        if (
            extra_file.is_file()
            and extra_file.name not in EXPECTED_REPORTS
            and extra_file.suffix in {".md", ".html"}
            and extra_file.stat().st_size > 0
        ):
            present_files.append(extra_file)

    if not present_files:
        logger.error(f"[gdrive reports sync] No valid report files found in '{REPORTS_DIR}'.")
        return 1

    logger.info(f"[gdrive reports sync] Connecting to Google Drive (Folder ID: {folder_id})...")
    service = GDriveService(
        credentials_path=settings.gdrive_credentials_file,
        token_path=settings.gdrive_token_file,
        folder_id=folder_id,
    )

    uploaded_count: int = 0
    for report_path in present_files:
        logger.info(f"[gdrive reports sync] Uploading/overwriting report: {report_path.name}")
        file_id: str | None = service.upload_file(report_path, overwrite=True)
        if not file_id:
            logger.error(
                f"[gdrive reports sync] Failed to upload '{report_path.name}' to Google Drive."
            )
            return 1
        uploaded_count += 1

    logger.success(
        f"[gdrive reports sync] Pushed {uploaded_count}/{len(present_files)} report(s) "
        "to Google Drive."
    )
    return 0


def main() -> int:
    """CLI entrypoint for pushing portfolio reports to Google Drive."""
    try:
        return push_reports_to_gdrive()
    except Exception as exc:
        logger.exception("[gdrive reports sync] Unexpected failure", exception=exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
