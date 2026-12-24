"""The sync version must come from the async one."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

SCRIPT: Path = Path(__file__).parent.parent / "scripts" / "generateSync.py"


def TestSyncVersionIsUpToDate() -> None:
    check: subprocess.CompletedProcess[str] = subprocess.run(
        [sys.executable, str(SCRIPT), "--check"], capture_output=True, text=True, check=False)
    assert check.returncode == 0, f"run scripts/generateSync.py\n{check.stdout}"
