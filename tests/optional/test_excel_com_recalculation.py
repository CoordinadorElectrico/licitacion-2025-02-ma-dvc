"""Integración opcional con una instalación real de Microsoft Excel."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from licitacion_2025_02.infrastructure.excel import recalculate_workbook_with_excel

pytestmark = pytest.mark.excel_com


@pytest.mark.skipif(
    os.name != "nt" or os.environ.get("RUN_EXCEL_COM_TESTS") != "1",
    reason="Requiere Windows, Microsoft Excel y RUN_EXCEL_COM_TESTS=1.",
)
def test_excel_com_recalculates_and_caches_formula(tmp_path: Path) -> None:
    workbook_path = tmp_path / "excel-com-smoke.xlsx"
    workbook = Workbook()
    workbook.active["A1"] = "=1+1"
    workbook.save(workbook_path)
    workbook.close()

    recalculate_workbook_with_excel(workbook_path, timeout_seconds=120)

    recalculated = load_workbook(workbook_path, data_only=True, read_only=True)
    try:
        assert recalculated.active["A1"].value == 2
    finally:
        recalculated.close()
