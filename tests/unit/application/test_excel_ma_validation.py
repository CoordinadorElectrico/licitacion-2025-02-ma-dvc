"""Pruebas del resultado de validación opcional Excel/Python."""

from __future__ import annotations

import pytest

from licitacion_2025_02.application.excel_ma_validation import (
    ExcelMaValidationReport,
    ExcelMaZoneValidation,
)


@pytest.mark.unit
def test_excel_validation_report_passes_only_when_all_zones_pass() -> None:
    passing = ExcelMaZoneValidation(
        zone="z2",
        rows_compared=10,
        pci_mismatch_count=0,
        mai_mismatch_count=0,
        price_mismatch_count=0,
        max_abs_pci_delta=0.0,
        max_abs_mai_delta=0.0,
        max_abs_price_delta=0.0,
    )
    failing = ExcelMaZoneValidation(
        zone="z3",
        rows_compared=10,
        pci_mismatch_count=1,
        mai_mismatch_count=0,
        price_mismatch_count=0,
        max_abs_pci_delta=1e-6,
        max_abs_mai_delta=0.0,
        max_abs_price_delta=0.0,
    )

    assert ExcelMaValidationReport(
        period="2026-06",
        tolerance=1e-9,
        workbook_path="control.xlsx",
        zones=(passing,),
    ).passed
    assert not ExcelMaValidationReport(
        period="2026-06",
        tolerance=1e-9,
        workbook_path="control.xlsx",
        zones=(passing, failing),
    ).passed
