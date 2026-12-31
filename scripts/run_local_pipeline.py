#!/usr/bin/env python3
"""Local pipeline runner executing `make snapshot` and `make report` sequentially.

Provides non-blocking exclusive file-lock concurrency protection (`fcntl.flock`)
and structured operational logging via `core_services.logger`.
"""

from __future__ import annotations

import argparse
import fcntl
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

# Ensure repository root is in sys.path when invoked directly.
_ROOT_DIR: Path = Path(__file__).resolve().parent.parent
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from core_services.logger import logger  # noqa: E402

PIPELINE_TARGETS: tuple[str, ...] = ("snapshot", "report")
DEFAULT_LOCK_FILENAME: str = "portfolio-manager-pipeline.lock"
LOCK_CONTENTION_EXIT_CODE: int = 75
MISSING_BINARY_EXIT_CODE: int = 127


def default_lock_path() -> Path:
    """Resolve the default lock file path under XDG_RUNTIME_DIR or system temp dir."""
    runtime_dir: str | None = os.environ.get("XDG_RUNTIME_DIR")
    base_dir: Path = Path(runtime_dir) if runtime_dir else Path(tempfile.gettempdir())
    return base_dir / DEFAULT_LOCK_FILENAME


def resolve_make_binary(make_bin: str | None = None) -> str:
    """Resolve the `make` executable path."""
    if make_bin:
        return make_bin
    return shutil.which("make") or "/usr/bin/make"


@contextmanager
def acquire_pipeline_lock(lock_path: Path) -> Iterator[Path]:
    """Acquire an exclusive non-blocking file lock for the local pipeline.

    Args:
        lock_path: Path to the lock file.

    Yields:
        The locked file path while the exclusive lock is held.

    Raises:
        BlockingIOError: If another pipeline instance already holds the lock.
    """
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_file = lock_path.open("a+", encoding="utf-8")
    acquired: bool = False
    try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        acquired = True
        lock_file.seek(0)
        lock_file.truncate()
        lock_file.write(f"{os.getpid()}\n")
        lock_file.flush()
        logger.info(f"[local runner] Acquired pipeline lock: {lock_path} (pid={os.getpid()})")
        yield lock_path
    finally:
        if acquired:
            fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            logger.info(f"[local runner] Released pipeline lock: {lock_path}")
        lock_file.close()


def run_make_target(
    target: str,
    repo_dir: Path,
    make_bin: str,
    dry_run: bool = False,
) -> int:
    """Execute a single `make` target in the repository directory.

    Args:
        target: Name of the Makefile target to run.
        repo_dir: Working directory containing the Makefile.
        make_bin: Path or name of the `make` executable.
        dry_run: When True, passes `-n` to `make` without executing recipes.

    Returns:
        The subprocess numeric exit code (`127` if the `make` binary is missing).
    """
    cmd: list[str] = [make_bin]
    if dry_run:
        cmd.append("-n")
    cmd.append(target)

    mode_label: str = "dry-run" if dry_run else "live"
    logger.info(f"[local runner] Starting target '{target}' ({mode_label}): {' '.join(cmd)}")
    started_at: float = time.monotonic()

    try:
        completed: subprocess.CompletedProcess[bytes] = subprocess.run(
            cmd,
            cwd=repo_dir,
            check=False,
        )
    except FileNotFoundError:
        logger.error(f"[local runner] Make executable not found: {make_bin}")
        return MISSING_BINARY_EXIT_CODE
    except OSError as exc:
        logger.error(f"[local runner] OS error executing target '{target}': {exc}")
        return 1

    elapsed: float = time.monotonic() - started_at
    if completed.returncode != 0:
        logger.error(
            f"[local runner] Target '{target}' failed with exit code "
            f"{completed.returncode} after {elapsed:.2f}s."
        )
        return completed.returncode

    logger.info(f"[local runner] Target '{target}' completed in {elapsed:.2f}s (exit 0).")
    return 0


def run_pipeline(
    repo_dir: Path = _ROOT_DIR,
    lock_path: Path | None = None,
    make_bin: str | None = None,
    dry_run: bool = False,
    targets: Sequence[str] = PIPELINE_TARGETS,
) -> int:
    """Run pipeline targets sequentially under an exclusive file lock.

    Args:
        repo_dir: Repository root directory containing the Makefile.
        lock_path: Optional override path for the concurrency lock file.
        make_bin: Optional override path for the `make` executable.
        dry_run: When True, runs each target with `make -n`.
        targets: Ordered sequence of Makefile targets to execute.

    Returns:
        `0` on full success, `75` on lock contention, or the failing stage exit code.
    """
    resolved_lock: Path = lock_path or default_lock_path()
    resolved_make: str = resolve_make_binary(make_bin)
    pipeline_start: float = time.monotonic()

    try:
        with acquire_pipeline_lock(resolved_lock):
            for target in targets:
                exit_code: int = run_make_target(
                    target=target,
                    repo_dir=repo_dir,
                    make_bin=resolved_make,
                    dry_run=dry_run,
                )
                if exit_code != 0:
                    logger.error(
                        f"[local runner] Aborting pipeline after '{target}' failure "
                        f"(exit {exit_code})."
                    )
                    return exit_code
    except BlockingIOError:
        logger.warning(
            f"[local runner] Another pipeline instance holds lock '{resolved_lock}'; "
            f"skipping overlapping run (exit {LOCK_CONTENTION_EXIT_CODE})."
        )
        return LOCK_CONTENTION_EXIT_CODE
    except KeyboardInterrupt:
        logger.warning("[local runner] Pipeline interrupted by user (exit 130).")
        return 130

    total_elapsed: float = time.monotonic() - pipeline_start
    logger.success(
        f"[local runner] Pipeline completed successfully ({', '.join(targets)}) "
        f"in {total_elapsed:.2f}s."
    )
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the local pipeline runner."""
    parser = argparse.ArgumentParser(
        description=(
            "Run `make snapshot` and `make report` sequentially with lock protection "
            "and structured logging."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Invoke `make -n` for each stage without executing recipes.",
    )
    parser.add_argument(
        "--repo-dir",
        type=Path,
        default=_ROOT_DIR,
        help="Repository root directory containing the Makefile.",
    )
    parser.add_argument(
        "--lock-file",
        type=Path,
        default=None,
        help="Explicit path for the concurrency lock file.",
    )
    parser.add_argument(
        "--make-bin",
        type=str,
        default=None,
        help="Explicit path to the `make` executable.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for the local pipeline runner."""
    args: argparse.Namespace = parse_args(argv)
    try:
        return run_pipeline(
            repo_dir=args.repo_dir,
            lock_path=args.lock_file,
            make_bin=args.make_bin,
            dry_run=args.dry_run,
        )
    except Exception as exc:
        logger.exception("[local runner] Unexpected failure", exception=exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
