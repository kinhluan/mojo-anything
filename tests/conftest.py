"""Shared test helpers: copy an example into a temp dir with a given port."""

from __future__ import annotations

import shutil
from pathlib import Path

from mojo_anything import manifest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
FIXTURES = ROOT / "fixtures"


def unit(tmp_path: Path, example: str, port_source: str) -> manifest.Manifest:
    src = EXAMPLES / example
    for f in src.iterdir():
        if f.is_file() and f.suffix in (".py", ".toml"):
            shutil.copy(f, tmp_path / f.name)
    (tmp_path / f"{example}.mojo").write_text(port_source)
    return manifest.load(tmp_path)


def checks(report: dict) -> dict[str, bool]:
    return {c["name"]: c["passed"] for c in report["checks"]}


def details(report: dict) -> dict[str, str]:
    return {c["name"]: c["detail"] for c in report["checks"]}
