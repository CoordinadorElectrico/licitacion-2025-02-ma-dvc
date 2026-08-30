"""Pruebas del smoke del ejecutable Windows portable."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from tools.build import portable_smoke

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


def test_smoke_launches_exe_without_python_or_custom_arguments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    archive = tmp_path / "portable.zip"
    archive.write_bytes(b"fixture")
    output = tmp_path / "smoke"
    captured: dict[str, Any] = {}

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(
        portable_smoke,
        "verify_portable_archive",
        lambda _archive, _config: {"status": "PASS"},
    )

    def extract(_archive: Path, destination: Path) -> Path:
        root = destination / "MA-DVC-0.4.10-windows-x64"
        root.mkdir()
        (root / "MA-DVC.exe").write_bytes(b"MZ")
        return root

    def run(command: list[str], **kwargs: Any) -> SimpleNamespace:
        captured["command"] = command
        captured["environment"] = dict(kwargs["env"])
        report_path = Path(captured["environment"]["MA_DVC_PORTABLE_CHECK"])
        workspace = Path(captured["environment"]["MA_DVC_WORKSPACE"])
        workspace.mkdir(parents=True)
        report_path.parent.mkdir(parents=True)
        report_path.write_text(
            json.dumps(
                {
                    "status": "PASS",
                    "requires_external_python": False,
                    "requires_git": False,
                    "requires_uv": False,
                    "requires_powershell": False,
                    "requires_administrator": False,
                }
            ),
            encoding="utf-8",
        )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(portable_smoke, "_extract_root", extract)
    monkeypatch.setattr(subprocess, "run", run)

    report = portable_smoke.run_portable_smoke(
        repo_root=ROOT,
        archive_path=archive,
        output_dir=output,
        keep=True,
    )

    assert report["status"] == "PASS"
    assert captured["command"] == [
        str(
            output
            / "Prueba portátil con espacios y acentos áéíóú"
            / "MA-DVC-0.4.10-windows-x64"
            / "MA-DVC.exe"
        )
    ]
    environment = captured["environment"]
    assert environment["MA_DVC_PORTABLE_CHECK"].endswith("portable_check.json")
    assert environment["MA_DVC_WORKSPACE"].endswith("workspace externo áéíóú")
