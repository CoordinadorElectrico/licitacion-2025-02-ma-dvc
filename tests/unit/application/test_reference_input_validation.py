"""Regresión del preflight semántico de referencias FR y pérdidas."""

from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.worksheet import Worksheet

from licitacion_2025_02.application.input_intake import requirements_for_period
from licitacion_2025_02.application.reference_input_validation import (
    FR_SHEET_SYSTEMS,
    detect_fr_sheet_layout,
    inspect_fr_workbook,
    inspect_losses_workbook,
    inspect_semester_catalogs,
)

pytestmark = pytest.mark.unit


def _write_fr(path: Path) -> None:
    workbook = Workbook()
    for index, (sheet_name, system) in enumerate(FR_SHEET_SYSTEMS):
        worksheet = cast(Worksheet, workbook.active) if index == 0 else workbook.create_sheet()
        worksheet.title = sheet_name
        worksheet.cell(1, 2, f"Tabla FR Sistema {system}")
        worksheet.cell(2, 2, "Punto de Retiro/Nudo Nacional")
        worksheet.cell(2, 3, f"PUNTO {system} 220")
        worksheet.cell(3, 2, f"Barra {system} 13.2")
        worksheet.cell(3, 3, 1.0)
    workbook.save(path)


def _write_losses(path: Path, *, include_july: bool) -> None:
    workbook = Workbook()
    worksheet = cast(Worksheet, workbook.active)
    worksheet.title = "Pérdidas"
    worksheet.append(["Fecha envío", "Fecha", "Sistema", "Factor de pérdida"])
    worksheet.append([None, None, None, "Energía"])
    months = list(range(1, 7)) + ([7] if include_july else [])
    for month in months:
        for system in ("A", "B", "C", "D", "E", "F"):
            worksheet.append([None, f"2026-{month:02d}-01", system, 1.01])
    workbook.save(path)


def _write_semester_catalogs(
    dictionary: Path,
    purchase_points: Path,
    *,
    fr_bar: str = "Barra E 13.2",
    purchase_point: str = "PUNTO E 220",
) -> None:
    dictionary.write_text(
        f"nombre_barra;tension;barra_fr\nBARRA_E;13;{fr_bar}\n",
        encoding="utf-8",
        newline="\n",
    )
    purchase_points.write_text(
        f"Barra_Pto_Compra\n{purchase_point}\n",
        encoding="utf-8",
        newline="\n",
    )


def test_detects_indented_second_row_fr_layout(tmp_path: Path) -> None:
    path = tmp_path / "fr.xlsx"
    _write_fr(path)
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        layout = detect_fr_sheet_layout(workbook["FR_SistemaA"])
    finally:
        workbook.close()
    assert layout.header_row == 2
    assert layout.withdrawal_column == 1
    assert layout.purchase_columns == ((2, "PUNTO A 220"),)


def test_fr_workbook_requires_usable_rows_in_every_system(tmp_path: Path) -> None:
    path = tmp_path / "fr.xlsx"
    _write_fr(path)
    report = inspect_fr_workbook(path)
    assert report["status"] == "PASS"
    sheets = report["sheets"]
    assert isinstance(sheets, list)
    assert len(sheets) == 6
    assert all(isinstance(item, dict) and item.get("factor_rows") == 1 for item in sheets)


def test_losses_preflight_blocks_missing_month_and_accepts_complete_month(
    tmp_path: Path,
) -> None:
    path = tmp_path / "losses.xlsx"
    _write_losses(path, include_july=False)
    blocked = inspect_losses_workbook(path, 2026, 7)
    assert blocked["status"] == "FAIL"
    blocked_errors = blocked["errors"]
    assert isinstance(blocked_errors, list)
    assert any("[LOSSES_MONTH_MISSING]" in str(error) for error in blocked_errors)

    _write_losses(path, include_july=True)
    ready = inspect_losses_workbook(path, 2026, 7)
    assert ready["status"] == "PASS"
    assert ready["systems"] == ["A", "B", "C", "D", "E", "F"]


def test_july_inventory_exposes_replaceable_annual_losses_workbook() -> None:
    requirements = {
        requirement.key: requirement for requirement in requirements_for_period("2026-07")
    }
    losses = requirements["losses_annual"]
    assert losses.category == "Anual"
    assert losses.extensions == ("xlsx",)
    assert losses.destination == (
        "inputs/annual/2026/dvc/perdidas_zonales/2026-ART-Perdidas Zonales.xlsx"
    )


def test_copied_semester_catalogs_are_cross_checked_against_fr(
    tmp_path: Path,
) -> None:
    workbook_path = tmp_path / "fr.xlsx"
    dictionary = tmp_path / "dictionary.csv"
    purchase_points = tmp_path / "purchase_points.csv"
    _write_fr(workbook_path)
    fr = inspect_fr_workbook(workbook_path)

    _write_semester_catalogs(dictionary, purchase_points)
    ready = inspect_semester_catalogs(dictionary, purchase_points, fr)
    assert ready["status"] == "PASS"

    _write_semester_catalogs(
        dictionary,
        purchase_points,
        fr_bar="Barra inexistente 13.2",
    )
    missing = inspect_semester_catalogs(dictionary, purchase_points, fr)
    assert missing["status"] == "FAIL"
    missing_errors = missing["errors"]
    assert isinstance(missing_errors, list)
    assert any("WITHDRAWAL_FR_MISSING" in str(error) for error in missing_errors)

    _write_semester_catalogs(
        dictionary,
        purchase_points,
        purchase_point="PUNTO DISTINTO 220",
    )
    invalid = inspect_semester_catalogs(dictionary, purchase_points, fr)
    assert invalid["status"] == "FAIL"
    invalid_errors = invalid["errors"]
    assert isinstance(invalid_errors, list)
    assert any("FR_PURCHASE_POINT_OUTSIDE_CATALOG" in str(error) for error in invalid_errors)
