"""Gate de presentación del workbook oficial."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from openpyxl import Workbook

from licitacion_2025_02.application.reporting.official_workbook import (
    CNE_BLOCK_HEADERS,
    CNE_DISTRIBUTOR_HEADERS,
    CNE_SUMMARY_HEADERS,
    CODE_NORMALIZATION_HEADERS,
    CODE_NORMALIZATION_SHEET,
    CONTRACT_BLOCK_SHEET,
    CONTRACT_SUMMARY_SHEET,
    DISTRIBUTOR_SUMMARY_SHEET,
    write_code_normalization_sheet,
    write_contract_summary_sheet,
    write_contract_trace_sheets,
    write_ma_interval_sheet,
)
from licitacion_2025_02.application.reporting.official_workbook_validation import (
    validate_official_workbook,
)
from licitacion_2025_02.application.reporting.workbook_style import (
    DVC_NUMBER_FORMAT,
    ENERGY_NUMBER_FORMAT,
    HOURS_NUMBER_FORMAT,
    PRICE_NUMBER_FORMAT,
    cell,
    configure_sheet_view,
)

pytestmark = pytest.mark.unit


def _ma_rows(zone: str) -> list[dict[str, str]]:
    return [
        {
            "fecha_operacional": "2026-06-01",
            "hora_operacional": "1",
            "cuarto_hora": str(quarter),
            "intervalo_operacional": f"20260601_01_{quarter}",
            "zona": zone,
            "barra_oferta": "A.JAHUEL" if zone == "Z2" else "CHARRUA",
            "tension_oferta_kv": "220",
            "cmg_usd_mwh": "90",
            "precio_energia_indexado_usd_mwh": "99.645960",
            "pci_usd_mwh": "90",
            "mai_usd_mwh": "-9.645960",
            "banda_ma": "inferior",
            "pmme_usd_mwh": "86.072",
            "limite_inferior_usd_mwh": "25.8216",
            "limite_activacion_inferior_usd_mwh": "43.0360",
            "limite_activacion_superior_usd_mwh": "129.1080",
            "limite_superior_usd_mwh": "146.3224",
        }
        for quarter in range(1, 5)
    ]


def _valid_workbook(path: Path) -> None:
    note = (
        "La Diferencia de Valorización del Contrato (DVC) corresponde al efecto "
        "económico neto. En consecuencia, un DVC positivo representa una mayor "
        "valorización neta del Contrato."
    )
    workbook = Workbook(write_only=True)

    cover = workbook.create_sheet("Portada")
    configure_sheet_view(cover)
    cover.append(["Portada"])
    cover.append([note])

    summary = workbook.create_sheet("Resumen")
    configure_sheet_view(summary)
    summary.append(["RESUMEN", "", "", "", "", "Interpretación del DVC"])
    summary.append(
        [
            "Precio energía indexado",
            "DVC total",
            "Energía equivalente total",
            "Horas operacionales",
            "",
            note,
        ]
    )
    summary.append(
        [
            cell(summary, 99.645960, style="kpi_value", number_format=PRICE_NUMBER_FORMAT),
            cell(summary, -1000, style="kpi_dvc", number_format=DVC_NUMBER_FORMAT),
            cell(summary, 1234, style="kpi_value", number_format=ENERGY_NUMBER_FORMAT),
            cell(summary, 720, style="kpi_value", number_format=HOURS_NUMBER_FORMAT),
        ]
    )

    methodology = workbook.create_sheet("Metodologia")
    configure_sheet_view(methodology)
    methodology.append(["Metodologia"])

    summary_row = {header: "x" for header in CNE_SUMMARY_HEADERS}
    summary_row.update(
        {
            "energia_equivalente_z2_mwh": "1",
            "energia_equivalente_z3_mwh": "2",
            "energia_equivalente_total_mwh": "3",
            "dvc_z2_usd": "4",
            "dvc_z3_usd": "5",
            "dvc_total_usd": "9",
        }
    )
    write_contract_summary_sheet(workbook, summary_rows=[summary_row])

    write_ma_interval_sheet(workbook, zone="Z2", rows=_ma_rows("Z2"), expected_intervals=4)
    write_ma_interval_sheet(workbook, zone="Z3", rows=_ma_rows("Z3"), expected_intervals=4)

    for name in ("Parametros", "Controles", "Fuentes", "Manifiesto"):
        sheet = workbook.create_sheet(name)
        configure_sheet_view(sheet)
        sheet.append([name])

    block_row = {header: "x" for header in CNE_BLOCK_HEADERS}
    block_row.update({"energia_equivalente_mwh": "3", "dvc_usd": "9", "filas_detalle": "4"})
    distributor_row = {header: "x" for header in CNE_DISTRIBUTOR_HEADERS}
    distributor_row.update(
        {
            "energia_equivalente_z2_mwh": "1",
            "energia_equivalente_z3_mwh": "2",
            "energia_equivalente_total_mwh": "3",
            "dvc_z2_usd": "4",
            "dvc_z3_usd": "5",
            "dvc_total_usd": "9",
        }
    )
    write_contract_trace_sheets(
        workbook,
        block_rows=[block_row],
        distributor_rows=[distributor_row],
    )
    normalization_row = {header: "x" for header in CODE_NORMALIZATION_HEADERS}
    normalization_row.update(
        {"estado": "NORMALIZED", "filas_fuente": "1", "energia_fuente_kwh": "10"}
    )
    write_code_normalization_sheet(workbook, mappings=[normalization_row])
    workbook.save(path)


def test_official_workbook_validation_passes_complete_publicable_book(tmp_path: Path) -> None:
    path = tmp_path / "official.xlsx"
    _valid_workbook(path)

    report = validate_official_workbook(
        path,
        expected_ma_intervals={"Z2": 4, "Z3": 4},
    )

    assert report.passed
    assert report.manual_edit_required is False
    assert all(check.status == "PASS" for check in report.checks)


def test_official_workbook_validation_detects_missing_productive_sheets(tmp_path: Path) -> None:
    path = tmp_path / "invalid.xlsx"
    workbook = Workbook()
    workbook.save(path)
    workbook.close()

    report = validate_official_workbook(
        path,
        expected_ma_intervals={"Z2": 4, "Z3": 4},
    )

    assert not report.passed
    assert report.manual_edit_required
    assert any(check.check_id == "workbook.required_sheets" for check in report.checks)


def test_excel_golden_policy_matches_runtime_contract() -> None:
    path = (
        Path(__file__).resolve().parents[3]
        / "golden"
        / "excel"
        / "official_workbook_policy_v1.json"
    )
    policy = json.loads(path.read_text(encoding="utf-8"))

    assert policy["zoom"] == 80
    assert policy["gridlines"] is False
    assert policy["ma_sheets"] == {
        "MA_15min_Z2": {"charts": 2, "series": [7, 1], "hidden_columns": ["O", "P", "Q", "R"]},
        "MA_15min_Z3": {"charts": 2, "series": [7, 1], "hidden_columns": ["O", "P", "Q", "R"]},
    }
    assert policy["sheet_order_prefix"] == [
        "Portada",
        "Resumen",
        "Metodologia",
        CONTRACT_SUMMARY_SHEET,
        "MA_15min_Z2",
        "MA_15min_Z3",
    ]
    assert policy["contract_sheets"] == [
        CONTRACT_SUMMARY_SHEET,
        CONTRACT_BLOCK_SHEET,
        DISTRIBUTOR_SUMMARY_SHEET,
        CODE_NORMALIZATION_SHEET,
    ]
    assert policy["summary_formats"] == {
        "Precio energía indexado": PRICE_NUMBER_FORMAT,
        "DVC total": DVC_NUMBER_FORMAT,
        "Energía equivalente total": ENERGY_NUMBER_FORMAT,
        "Horas operacionales": HOURS_NUMBER_FORMAT,
    }
    assert policy["dvc_total_font_rgb"] == "C00000"
