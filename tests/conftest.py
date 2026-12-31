"""Global test configuration and hermetic environment fixtures."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Generator
from pathlib import Path

import pytest

# Hermetic session-level CONFIG_DIR to isolate tests from host filesystem
_SESSION_TEMP_DIR = tempfile.TemporaryDirectory()
_SESSION_CONFIG_DIR = Path(_SESSION_TEMP_DIR.name)
_SESSION_GEMINI_ENV = _SESSION_CONFIG_DIR / "credentials" / "gemini" / "api.env"
_SESSION_GEMINI_ENV.parent.mkdir(parents=True, exist_ok=True)
_SESSION_GEMINI_ENV.write_text(
    "GEMINI_API_KEY=test-session-key\nGEMINI_MODEL=gemini-test-session-model\n",
    encoding="utf-8",
)

# Apply hermetic default CONFIG_DIR before module imports
os.environ["CONFIG_DIR"] = str(_SESSION_CONFIG_DIR)


@pytest.fixture(scope="session", autouse=True)
def hermetic_test_env() -> Generator[Path]:
    """Provide a clean, isolated configuration directory for the test suite."""
    yield _SESSION_CONFIG_DIR
    _SESSION_TEMP_DIR.cleanup()
