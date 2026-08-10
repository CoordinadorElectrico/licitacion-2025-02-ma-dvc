"""Pruebas de la frontera opcional PowerShell/Excel COM."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import NoReturn

import pytest

from licitacion_2025_02.domain.errors import ExecutionError
from licitacion_2025_02.infrastructure import excel as excel_module

pytestmark = pytest.mark.unit


def _simulate_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(excel_module, "_find_powershell_executable", lambda: "pwsh.exe")


def test_find_powershell_prefers_first_available(monkeypatch: pytest.MonkeyPatch) -> None:
    observed: list[str] = []

    def fake_which(name: str) -> str | None:
        observed.append(name)
        return "C:/PowerShell/powershell.exe" if name == "powershell.exe" else None

    monkeypatch.setattr(shutil, "which", fake_which)

    assert excel_module._find_powershell_executable().endswith("powershell.exe")
    assert observed == ["powershell.exe"]


def test_find_powershell_reports_absence(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: None)

    with pytest.raises(ExecutionError, match="No se encontró"):
        excel_module._find_powershell_executable()


def test_recalculation_is_windows_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(os, "name", "posix")

    with pytest.raises(ExecutionError, match="solo está disponible en Windows"):
        excel_module.recalculate_workbook_with_excel(tmp_path / "missing.xlsx")


def test_recalculation_validates_timeout_and_path(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _simulate_windows(monkeypatch)
    workbook_path = tmp_path / "book.xlsx"
    workbook_path.write_bytes(b"xlsx")

    with pytest.raises(ValueError, match="mayor que cero"):
        excel_module.recalculate_workbook_with_excel(workbook_path, timeout_seconds=0)

    with pytest.raises(FileNotFoundError, match="No existe el workbook"):
        excel_module.recalculate_workbook_with_excel(tmp_path / "missing.xlsx")


def test_recalculation_invokes_encoded_powershell(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _simulate_windows(monkeypatch)
    workbook_path = tmp_path / "book's.xlsx"
    workbook_path.write_bytes(b"xlsx")
    captured: dict[str, object] = {}

    def fake_run(command: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        captured["command"] = command
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)

    excel_module.recalculate_workbook_with_excel(workbook_path, timeout_seconds=7)

    command = captured["command"]
    assert isinstance(command, list)
    assert command[0] == "pwsh.exe"
    assert "-EncodedCommand" in command
    assert captured["kwargs"] == {
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "timeout": 7,
        "check": False,
    }


@pytest.mark.parametrize(
    ("failure_factory", "message"),
    [
        (lambda: subprocess.TimeoutExpired(["pwsh"], 1), "excedió el tiempo máximo"),
        (lambda: OSError("blocked"), "No fue posible iniciar PowerShell"),
    ],
)
def test_recalculation_wraps_process_failures(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_factory: Callable[[], BaseException],
    message: str,
) -> None:
    _simulate_windows(monkeypatch)
    workbook_path = tmp_path / "book.xlsx"
    workbook_path.write_bytes(b"xlsx")

    def fail(*_args: object, **_kwargs: object) -> NoReturn:
        raise failure_factory()

    monkeypatch.setattr(subprocess, "run", fail)

    with pytest.raises(ExecutionError, match=message):
        excel_module.recalculate_workbook_with_excel(workbook_path, timeout_seconds=1)


def test_recalculation_reports_powershell_diagnostics(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _simulate_windows(monkeypatch)
    workbook_path = tmp_path / "book.xlsx"
    workbook_path.write_bytes(b"xlsx")
    result = subprocess.CompletedProcess(
        ["pwsh"],
        5,
        stdout="detalle salida",
        stderr="detalle error",
    )
    monkeypatch.setattr(subprocess, "run", lambda *_args, **_kwargs: result)

    with pytest.raises(ExecutionError, match="detalle error"):
        excel_module.recalculate_workbook_with_excel(workbook_path)
