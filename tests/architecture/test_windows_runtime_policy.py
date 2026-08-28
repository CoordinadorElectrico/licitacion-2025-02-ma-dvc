"""Invariantes de Windows, UTF-8, workspace y ausencia de PowerShell."""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.architecture
ROOT = Path(__file__).resolve().parents[2]


def test_productive_source_has_no_silent_replacement_decoding() -> None:
    offenders: list[str] = []
    for path in (ROOT / "src").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if 'errors="replace"' in text or "errors='replace'" in text:
            offenders.append(path.relative_to(ROOT).as_posix())
    assert offenders == []


def test_runtime_and_operator_paths_do_not_depend_on_powershell() -> None:
    offenders: list[str] = []
    roots = (
        ROOT / "src",
        ROOT / "docs",
        ROOT / ".github" / "workflows",
    )
    for base in roots:
        for path in base.rglob("*"):
            if not path.is_file() or path.suffix not in {".py", ".md", ".yml", ".yaml"}:
                continue
            text = path.read_text(encoding="utf-8").casefold()
            if "powershell" in text or "pwsh" in text:
                offenders.append(path.relative_to(ROOT).as_posix())
    assert offenders == []


def test_cli_bootstraps_encoding_before_console_creation() -> None:
    source = (ROOT / "src" / "licitacion_2025_02" / "cli.py").read_text(encoding="utf-8")
    assert source.index("bootstrap_runtime_encoding()") < source.index("Console(highlight=False)")


def test_excel_com_extra_is_windows_only_and_pinned() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "pywin32==312; sys_platform == 'win32'" in pyproject
