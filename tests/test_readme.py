"""The code in the README must fit the library."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT: Path = Path(__file__).parent.parent


def TestSnippetsHaveTheRightTypes(tmp_path: Path) -> None:
    """Every snippet is complete, and mypy finds nothing wrong with it."""
    snippets: list[str] = re.findall(pattern=r"```python\n(.*?)```", string=(ROOT / "README.md").read_text(),
                                     flags=re.DOTALL)
    assert len(snippets) > 20

    for number, snippet in enumerate(snippets):
        (tmp_path / f"snippet{number}.py").write_text(snippet)

    command: list[str] = [sys.executable, "-m", "mypy", "--config-file", str(ROOT / "pyproject.toml"), str(tmp_path)]
    check: subprocess.CompletedProcess[str] = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, check=False)
    assert check.returncode == 0, check.stdout


def TestExamplesAreListed() -> None:
    readme: str = (ROOT / "README.md").read_text()

    for example in (ROOT / "examples").glob("*.py"):
        assert f"(examples/{example.name})" in readme
