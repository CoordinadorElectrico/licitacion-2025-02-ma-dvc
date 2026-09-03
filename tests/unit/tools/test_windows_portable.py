"""Pruebas unitarias del constructor Windows portable."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools.build.portable_common import load_portable_config
from tools.build.windows_portable import (
    _dependency_lines,
    _locate_bundle_root,
    _operation_readme,
    _root_pyproject,
    _write_staging_project,
)

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


def test_staging_project_is_minimal_pinned_and_contains_icon(tmp_path: Path) -> None:
    config = load_portable_config(ROOT / "config/distribution/windows_portable.toml")
    staging = tmp_path / "staging"

    _write_staging_project(ROOT, staging, config, version="0.4.10", build_number=42)

    pyproject = (staging / "pyproject.toml").read_text(encoding="utf-8")
    assert 'requires-python = "==3.12.*"' in pyproject
    assert '"flet==0.86.5"' in pyproject
    assert "[tool.flet.windows]" in pyproject
    assert 'artifact = "MA-DVC"' in pyproject
    assert "[tool.flet.boot_screen]" in pyproject
    assert (staging / "src/main.py").is_file()
    assert (staging / "src/assets/icon_windows.png").is_file()
    assert (staging / "src/licitacion_2025_02/presentation/gui/portable.py").is_file()


def test_locked_dependencies_and_operator_readme_are_explicit() -> None:
    config = load_portable_config(ROOT / "config/distribution/windows_portable.toml")
    dependencies = _dependency_lines(ROOT, config)
    readme = _operation_readme(config, "0.4.10")

    assert dependencies == (
        "flet==0.86.5",
        "lxml==6.1.1",
        "openpyxl==3.1.5",
        "pydantic==2.13.4",
        "rich==15.0.0",
        "typer==0.27.1",
    )
    assert "No requiere Python, uv, Git, PowerShell" in readme
    assert "%LOCALAPPDATA%\\MA-DVC" in readme
    assert "CoordinadorElectrico\\ma-dvc" not in readme
    assert 'name = "licitacion-2025-02-ma-dvc"' in _root_pyproject(
        "licitacion-2025-02-ma-dvc", "0.4.10"
    )


def test_locate_bundle_root_requires_single_executable_and_data(tmp_path: Path) -> None:
    bundle = tmp_path / "output"
    bundle.mkdir()
    executable = bundle / "MA-DVC.exe"
    executable.write_bytes(b"exe")
    (bundle / "data").mkdir()

    assert _locate_bundle_root(tmp_path, "MA-DVC") == bundle
    (tmp_path / "other").mkdir()
    (tmp_path / "other/MA-DVC.exe").write_bytes(b"exe")
    with pytest.raises(FileNotFoundError, match="único"):
        _locate_bundle_root(tmp_path, "MA-DVC")
