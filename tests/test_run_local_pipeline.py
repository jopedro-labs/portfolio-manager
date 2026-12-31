"""Unit tests for scripts/run_local_pipeline.py."""

from __future__ import annotations

import fcntl
import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts import run_local_pipeline


def test_run_pipeline_executes_snapshot_then_report(tmp_path: Path) -> None:
    """Pipeline runs `make snapshot` followed by `make report` in order."""
    lock_file = tmp_path / "pipeline.lock"
    calls: list[tuple[list[str], Path]] = []

    def fake_run(
        cmd: list[str],
        cwd: Path,
        check: bool = False,
    ) -> subprocess.CompletedProcess[bytes]:
        assert check is False
        calls.append((cmd, cwd))
        return subprocess.CompletedProcess(args=cmd, returncode=0)

    with patch("scripts.run_local_pipeline.subprocess.run", side_effect=fake_run):
        exit_code = run_local_pipeline.run_pipeline(
            repo_dir=tmp_path,
            lock_path=lock_file,
            make_bin="/usr/bin/make",
        )

    assert exit_code == 0
    assert calls == [
        (["/usr/bin/make", "snapshot"], tmp_path),
        (["/usr/bin/make", "report"], tmp_path),
    ]


def test_run_pipeline_dry_run_passes_dash_n(tmp_path: Path) -> None:
    """Dry-run mode passes `-n` to `make` for each target."""
    lock_file = tmp_path / "pipeline.lock"
    completed: subprocess.CompletedProcess[bytes] = subprocess.CompletedProcess(
        args=[],
        returncode=0,
    )

    with patch("scripts.run_local_pipeline.subprocess.run", return_value=completed) as mock_run:
        exit_code = run_local_pipeline.run_pipeline(
            repo_dir=tmp_path,
            lock_path=lock_file,
            make_bin="/usr/bin/make",
            dry_run=True,
        )

    assert exit_code == 0
    assert mock_run.call_count == 2
    assert mock_run.call_args_list[0].args[0] == ["/usr/bin/make", "-n", "snapshot"]
    assert mock_run.call_args_list[1].args[0] == ["/usr/bin/make", "-n", "report"]


def test_run_pipeline_stops_when_snapshot_fails(tmp_path: Path) -> None:
    """A failing `snapshot` stage aborts before invoking `report`."""
    lock_file = tmp_path / "pipeline.lock"
    failed: subprocess.CompletedProcess[bytes] = subprocess.CompletedProcess(
        args=["/usr/bin/make", "snapshot"],
        returncode=2,
    )

    with patch("scripts.run_local_pipeline.subprocess.run", return_value=failed) as mock_run:
        exit_code = run_local_pipeline.run_pipeline(
            repo_dir=tmp_path,
            lock_path=lock_file,
            make_bin="/usr/bin/make",
        )

    assert exit_code == 2
    assert mock_run.call_count == 1
    assert mock_run.call_args_list[0].args[0] == ["/usr/bin/make", "snapshot"]


def test_run_pipeline_aborts_on_lock_contention(tmp_path: Path) -> None:
    """An active exclusive lock prevents concurrent runs and returns exit 75."""
    lock_file = tmp_path / "pipeline.lock"
    with lock_file.open("a+", encoding="utf-8") as held_lock:
        fcntl.flock(held_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            with patch("scripts.run_local_pipeline.subprocess.run") as mock_run:
                exit_code = run_local_pipeline.run_pipeline(
                    repo_dir=tmp_path,
                    lock_path=lock_file,
                    make_bin="/usr/bin/make",
                )
        finally:
            fcntl.flock(held_lock.fileno(), fcntl.LOCK_UN)

    assert exit_code == run_local_pipeline.LOCK_CONTENTION_EXIT_CODE
    mock_run.assert_not_called()


def test_run_pipeline_releases_lock_between_sequential_runs(tmp_path: Path) -> None:
    """Lock is released cleanly so subsequent runs succeed."""
    lock_file = tmp_path / "pipeline.lock"
    completed: subprocess.CompletedProcess[bytes] = subprocess.CompletedProcess(
        args=[],
        returncode=0,
    )

    with patch("scripts.run_local_pipeline.subprocess.run", return_value=completed):
        first_exit = run_local_pipeline.run_pipeline(
            repo_dir=tmp_path,
            lock_path=lock_file,
            make_bin="/usr/bin/make",
        )
        second_exit = run_local_pipeline.run_pipeline(
            repo_dir=tmp_path,
            lock_path=lock_file,
            make_bin="/usr/bin/make",
        )

    assert first_exit == 0
    assert second_exit == 0


def test_run_pipeline_handles_missing_make_binary(tmp_path: Path) -> None:
    """Missing `make` executable returns exit 127 without raising."""
    lock_file = tmp_path / "pipeline.lock"
    mock_run: MagicMock = MagicMock(side_effect=FileNotFoundError("make not found"))

    with patch("scripts.run_local_pipeline.subprocess.run", mock_run):
        exit_code = run_local_pipeline.run_pipeline(
            repo_dir=tmp_path,
            lock_path=lock_file,
            make_bin="/nonexistent/make",
        )

    assert exit_code == run_local_pipeline.MISSING_BINARY_EXIT_CODE
    assert mock_run.call_count == 1
