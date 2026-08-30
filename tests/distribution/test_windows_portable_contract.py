"""Contrato estático de la distribución Windows portable."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.distribution
ROOT = Path(__file__).resolve().parents[2]


def test_portable_distribution_assets_and_runtime_are_versioned() -> None:
    required = (
        "assets/windows/icon_windows.png",
        "config/distribution/windows_portable.toml",
        "src/portable_main.py",
        "src/licitacion_2025_02/presentation/gui/portable.py",
        "tools/build/windows_portable.py",
        "tools/build/consume_ci_artifact.py",
        "tools/build/verify_portable.py",
        "tools/build/portable_smoke.py",
        "tools/build/sbom.py",
    )
    for relative in required:
        assert (ROOT / relative).is_file(), relative

    with (ROOT / "config/distribution/windows_portable.toml").open("rb") as file:
        config = tomllib.load(file)
    assert config["architecture"] == "x64"
    assert config["python_version"] == "3.12"
    assert config["flet_version"] == "0.86.5"
    assert config["flutter_version"] == "3.44.8"
    assert "inputs/monthly" not in config["runtime"]["resource_directories"]


def test_windows_workflow_uses_cmd_and_publishes_verified_portable_artifact() -> None:
    workflow = (ROOT / ".github/workflows/windows-portable.yml").read_text(encoding="utf-8")
    required = (
        "windows-2022",
        "shell: cmd",
        "uv sync --locked --extra dev",
        "python -m tools.build.windows_portable",
        "python -m tools.build.verify_portable",
        "python -m tools.build.portable_smoke",
        "actions/upload-artifact@",
        "_dist/windows-portable",
        "WINDOWS_SIGNING_PFX_BASE64",
        "WINDOWS_SIGNING_PFX_PASSWORD",
    )
    for fragment in required:
        assert fragment in workflow
    assert "powershell" not in workflow.casefold()
    assert "push:" in workflow
    assert "branches: [dev]" in workflow
    assert "MA_DVC_PORTABLE_CHECK" in (ROOT / "tools/build/portable_smoke.py").read_text(
        encoding="utf-8"
    )


def test_distribution_code_does_not_require_powershell_or_admin() -> None:
    paths = (
        ROOT / "src/licitacion_2025_02/presentation/gui/portable.py",
        ROOT / "tools/build/windows_portable.py",
        ROOT / "tools/build/portable_smoke.py",
    )
    text = "\n".join(path.read_text(encoding="utf-8") for path in paths)
    assert "powershell.exe" not in text.casefold()
    assert "pwsh.exe" not in text.casefold()
    assert "runas" not in text.casefold()
    assert "shell=True" not in text
