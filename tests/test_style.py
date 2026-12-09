"""Python code is ruff-formatted and lint-clean under the repo's own config."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "args",
    [["format", "--check", "."], ["check", "."]],
    ids=["ruff-format", "ruff-check"],
)
def test_ruff(args: list[str]) -> None:
    p = subprocess.run(
        [sys.executable, "-m", "ruff", *args], check=False, cwd=ROOT, capture_output=True, text=True
    )
    assert p.returncode == 0, f"run `uv run ruff {' '.join(args[:1])} .`\n{p.stdout}{p.stderr}"
