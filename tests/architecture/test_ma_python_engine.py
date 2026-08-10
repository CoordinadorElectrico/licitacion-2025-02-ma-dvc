"""Invariantes arquitectónicos del motor MA Python."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CALCULATOR = ROOT / "src" / "licitacion_2025_02" / "steps" / "calcular_mai_15min.py"
REPORT = ROOT / "src" / "licitacion_2025_02" / "steps" / "generar_reporte_ma_excel.py"
DVC_REPORT = ROOT / "src" / "licitacion_2025_02" / "steps" / "generar_reporte_dvc_excel.py"


def test_productive_ma_calculation_does_not_depend_on_excel() -> None:
    content = CALCULATOR.read_text(encoding="utf-8")

    for forbidden in (
        "openpyxl",
        "subprocess",
        "Excel.Application",
        "recalc_workbook_with_excel",
        "precio_contrato_usd_mwh",
    ):
        assert forbidden not in content


def test_ma_report_consumes_python_results() -> None:
    content = REPORT.read_text(encoding="utf-8")

    assert "pci_usd_mwh" in content
    assert "mai_usd_mwh" in content
    assert "recalculate_workbook_with_excel" not in content
    assert "Microsoft Excel no es requerido" in content


def test_dvc_report_uses_canonical_ma_fields() -> None:
    content = DVC_REPORT.read_text(encoding="utf-8")

    assert '"precio_energia_indexado_usd_mwh"' in content
    assert '"pci_usd_mwh"' in content
