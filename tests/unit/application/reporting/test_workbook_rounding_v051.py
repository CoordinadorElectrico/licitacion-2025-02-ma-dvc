"""Numeric rounding and workbook display must agree without editing the source template."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.application.reporting.ma_parameters import synchronize_ma_template_copy
from licitacion_2025_02.application.reporting.official_workbook import write_ma_interval_sheet
from licitacion_2025_02.application.reporting.rounding_presentation import parameter_cell_format
from licitacion_2025_02.domain.period import Period
from licitacion_2025_02.domain.rounding import PARAMETER_NUMBER_FORMAT, ROUNDING_NOTE

ROOT = Path(__file__).resolve().parents[4]
TEMPLATE = ROOT / "templates/ma/MA_Licitacion2025_02_template.xlsx"
pytestmark = pytest.mark.unit


def test_template_copy_uses_applied_values_and_leaves_source_unchanged() -> None:
    before = hashlib.sha256(TEMPLATE.read_bytes()).hexdigest()
    project = load_project_configuration(ROOT)
    book = load_workbook(TEMPLATE)
    try:
        synchronize_ma_template_copy(book, project, Period(2026, 2))
        price = book["Precio"]
        assert price["E42"].value == 323.885  # true halfway case
        assert price["I42"].value == 322.774
        assert price["K42"].value == 99.039
        assert price["F25"].value == 99.039
        assert price["F26"].value == 323.885
        assert price["F27"].value == 322.774
        assert all(
            price[x].number_format == PARAMETER_NUMBER_FORMAT for x in ("E42", "I42", "K42", "F25")
        )
        assert price["K50"].value is None  # October requires July CPI, unavailable
        assert "incompleta" in str(price["L50"].value)
        assert price["B33"].value == ROUNDING_NOTE
        mechanism = book["Mecanismo_Ajuste_Precios"]
        assert [mechanism[f"AG{i}"].value for i in range(6, 11)] == [
            146.322,
            129.108,
            86.072,
            43.036,
            25.822,
        ]
    finally:
        book.close()
    assert hashlib.sha256(TEMPLATE.read_bytes()).hexdigest() == before


def test_excel_control_retains_independent_formulas_with_explicit_rounding() -> None:
    book = load_workbook(TEMPLATE)
    try:
        synchronize_ma_template_copy(
            book, load_project_configuration(ROOT), Period(2026, 2), formula_control=True
        )
        price = book["Precio"]
        assert "ROUND(AVERAGEIFS" in str(price["E42"].value)
        assert "COUNTIFS" in str(price["E42"].value)
        assert "ROUND(AVERAGEIFS" in str(price["I42"].value)
        assert "ROUND(" in str(price["K42"].value)
        assert book["Mecanismo_Ajuste_Precios"]["AG10"].value == "=ROUND(0.3*PMMe,3)"
        assert "ROUND(1.7*PMMe,3)" in str(book["cmgYYMM_1h__BARRA"]["J2"].value)
    finally:
        book.close()


def test_official_sheet_formats_applied_price_not_cmg_or_ma(tmp_path: Path) -> None:
    book = Workbook(write_only=True)
    rows = [
        {
            "fecha_operacional": "2026-07-01",
            "hora_operacional": "1",
            "cuarto_hora": "1",
            "intervalo_operacional": "20260701_01_1",
            "zona": "Z2",
            "barra_oferta": "A.JAHUEL",
            "tension_oferta_kv": "220",
            "cmg_usd_mwh": "25.8219",
            "precio_energia_indexado_usd_mwh": "100.065",
            "pci_usd_mwh": "25.822",
            "mai_usd_mwh": "-74.243",
            "banda_ma": "lower_capped",
            "pmme_usd_mwh": "86.072",
            "limite_inferior_usd_mwh": "25.822",
            "limite_activacion_inferior_usd_mwh": "43.036",
            "limite_activacion_superior_usd_mwh": "129.108",
            "limite_superior_usd_mwh": "146.322",
        }
    ]
    name, _ = write_ma_interval_sheet(
        book,
        zone="Z2",
        rows=rows,
        expected_intervals=1,
        parameter_number_format=PARAMETER_NUMBER_FORMAT,
    )
    path = tmp_path / "ma.xlsx"
    book.save(path)
    loaded = load_workbook(path)
    try:
        sheet = loaded[name]
        assert sheet["J2"].value == 100.065
        assert sheet["J2"].number_format == PARAMETER_NUMBER_FORMAT
        assert sheet["O2"].number_format == PARAMETER_NUMBER_FORMAT
        assert sheet["I2"].number_format == "#,##0.000000"
        assert sheet["L2"].number_format == "#,##0.000000"
    finally:
        loaded.close()


def test_parameters_format_is_scoped_not_global() -> None:
    assert (
        parameter_cell_format({"seccion": "Indexación CPI", "parametro": "index_2_base"})
        == PARAMETER_NUMBER_FORMAT
    )
    assert parameter_cell_format({"seccion": "MA", "parametro": "1.7x"}) == PARAMETER_NUMBER_FORMAT
    assert parameter_cell_format({"seccion": "DVC", "parametro": "fmPO_Z2"}) is None
