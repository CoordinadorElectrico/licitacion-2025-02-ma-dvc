"""Pruebas de la frontera opcional pywin32/Excel COM."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from licitacion_2025_02.domain.errors import ExecutionError
from licitacion_2025_02.infrastructure import windows_excel as excel_module

pytestmark = pytest.mark.unit


def test_recalculation_is_windows_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(os, "name", "posix")
    with pytest.raises(ExecutionError, match="solo está disponible en Windows"):
        excel_module.recalculate_workbook_with_excel(tmp_path / "missing.xlsx")


def test_recalculation_validates_timeout_path_and_optional_extra(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(os, "name", "nt")
    workbook = tmp_path / "book.xlsx"
    workbook.write_bytes(b"xlsx")

    with pytest.raises(ValueError, match="mayor que cero"):
        excel_module.recalculate_workbook_with_excel(workbook, timeout_seconds=0)
    with pytest.raises(FileNotFoundError):
        excel_module.recalculate_workbook_with_excel(tmp_path / "missing.xlsx")

    monkeypatch.setattr(excel_module, "_pywin32_available", lambda: False)
    with pytest.raises(ExecutionError, match="extra opcional excel-com"):
        excel_module.recalculate_workbook_with_excel(workbook)


def test_recalculation_uses_spawn_worker_without_shell(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(excel_module, "_pywin32_available", lambda: True)
    workbook = tmp_path / "cálculo.xlsx"
    workbook.write_bytes(b"xlsx")
    observed: dict[str, Any] = {}

    class FakeQueue:
        def get_nowait(self) -> dict[str, str]:
            return {"status": "PASS"}

        def close(self) -> None:
            return None

        def join_thread(self) -> None:
            return None

    class FakeProcess:
        is_alive_value = False
        exitcode = 0

        def start(self) -> None:
            observed["started"] = True

        def join(self, timeout: int) -> None:
            observed["timeout"] = timeout

        def is_alive(self) -> bool:
            return self.is_alive_value

    class FakeContext:
        def Queue(self, maxsize: int) -> FakeQueue:
            observed["maxsize"] = maxsize
            return FakeQueue()

        def Process(self, **kwargs: Any) -> FakeProcess:
            observed["process"] = kwargs
            return FakeProcess()

    monkeypatch.setattr(
        "licitacion_2025_02.infrastructure.windows_excel.multiprocessing.get_context",
        lambda mode: FakeContext(),
    )

    excel_module.recalculate_workbook_with_excel(workbook, timeout_seconds=7)

    assert observed["started"] is True
    assert observed["timeout"] == 7
    assert observed["maxsize"] == 1
    process = observed["process"]
    assert isinstance(process, dict)
    assert process["name"] == "ma-dvc-excel-com"
    assert process["args"] == (str(workbook.resolve()), process["args"][1])
