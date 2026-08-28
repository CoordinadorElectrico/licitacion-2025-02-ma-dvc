"""Pruebas de agregación y hojas productivas del informe oficial."""

from __future__ import annotations

import csv
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from licitacion_2025_02.application.reporting.official_workbook import (
    aggregate_cne_block_rows,
    aggregate_distributor_rows,
    validate_cne_totals,
    write_ma_interval_sheet,
)

pytestmark = pytest.mark.unit


def _write_csv(
    path: Path,
    headers: Sequence[str],
    rows: Sequence[Sequence[object]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(headers)
        writer.writerows(rows)


def test_cne_block_and_distributor_aggregation_happens_after_valuation(tmp_path: Path) -> None:
    source = tmp_path / "dvc_cne_15min.csv"
    headers = [
        "concesionaria_id",
        "concesionaria_nombre",
        "distribuidora_id",
        "grupo_balance_id",
        "grupo_balance_fuente",
        "nombre_corto",
        "bloque_id",
        "zona",
        "metodo_asignacion",
        "codigo_contrato_cne",
        "suministrador_id",
        "suministrador_nombre_fuente",
        "energia_equivalente_mwh",
        "dvc_usd",
    ]
    rows = [
        [
            "DX",
            "Distribuidora",
            "DX",
            "SUM_DX",
            "SUM_DX_A",
            "SUM_DX_A",
            "A",
            "Z2",
            "ASIGNACION_DX",
            "CNE-A",
            "SUP",
            "Suministrador",
            "1",
            "2",
        ],
        [
            "DX",
            "Distribuidora",
            "DX",
            "SUM_DX",
            "SUM_DX_B",
            "SUM_DX_B",
            "B",
            "Z2",
            "ASIGNACION_DX",
            "CNE-B",
            "SUP",
            "Suministrador",
            "3",
            "6",
        ],
        [
            "DX",
            "Distribuidora",
            "DX",
            "SUM_DX",
            "SUM_DX_C",
            "SUM_DX_C",
            "C",
            "Z3",
            "ASIGNACION_DX",
            "CNE-C",
            "SUP",
            "Suministrador",
            "5",
            "10",
        ],
    ]
    _write_csv(source, headers, rows)

    blocks = aggregate_cne_block_rows(source)
    distributors = aggregate_distributor_rows(blocks)

    assert len(blocks) == 3
    assert [row["nombre_corto"] for row in blocks] == ["SUM_DX_A", "SUM_DX_B", "SUM_DX_C"]
    assert [row["codigo_contrato"] for row in blocks] == ["CNE-A", "CNE-B", "CNE-C"]
    assert len(distributors) == 1
    assert distributors[0]["bloques_incluidos"] == "A,B,C"
    assert distributors[0]["energia_equivalente_total_mwh"] == Decimal("9")
    assert distributors[0]["dvc_total_usd"] == Decimal("18")


def test_cne_summary_must_reconcile_with_aggregate() -> None:
    summary = [
        {"energia_equivalente_total_mwh": "9", "dvc_total_usd": "18"},
    ]
    observed = validate_cne_totals(
        summary,
        {"energia_eq_total_mwh": "9", "DVC_total_usd": "18"},
        {"status": "PASS", "issues": []},
    )
    assert observed == {
        "energia_equivalente_total_mwh": "9",
        "dvc_total_usd": "18",
        "status": "PASS",
    }


def test_ma_sheet_contains_one_row_per_interval_and_two_charts(tmp_path: Path) -> None:
    workbook = Workbook(write_only=True)
    rows = [
        {
            "fecha_operacional": "2026-06-01",
            "hora_operacional": "1",
            "cuarto_hora": str(quarter),
            "intervalo_operacional": f"20260601_01_{quarter}",
            "zona": "Z2",
            "barra_oferta": "A.JAHUEL",
            "tension_oferta_kv": "220",
            "cmg_usd_mwh": str(80 + quarter),
            "precio_energia_indexado_usd_mwh": "99.645960",
            "pci_usd_mwh": str(80 + quarter),
            "mai_usd_mwh": str(quarter),
            "banda_ma": "central",
            "pmme_usd_mwh": "86.072",
            "limite_inferior_usd_mwh": "25.8216",
            "limite_activacion_inferior_usd_mwh": "43.0360",
            "limite_activacion_superior_usd_mwh": "129.1080",
            "limite_superior_usd_mwh": "146.3224",
        }
        for quarter in range(1, 5)
    ]
    name, count = write_ma_interval_sheet(
        workbook,
        zone="Z2",
        rows=rows,
        expected_intervals=4,
    )
    output = tmp_path / "ma.xlsx"
    workbook.save(output)

    loaded = load_workbook(output, read_only=False, data_only=False)
    try:
        sheet = loaded[name]
        assert count == 4
        assert sheet.max_row == 5
        charts = getattr(sheet, "_charts", [])
        assert len(charts) == 2
        assert [len(chart.series) for chart in charts] == [7, 1]
        assert charts[0].anchor.ext.cx / 360000 >= 30
        assert charts[0].anchor.ext.cy / 360000 >= 13
        assert charts[1].legend is None
        assert sheet.sheet_view.zoomScale == 80
        assert sheet.sheet_view.showGridLines is False
        assert all(sheet.column_dimensions[column].hidden for column in ("O", "P", "Q", "R"))
        assert sheet["I2"].number_format == "#,##0.000000"
        assert sheet["L2"].number_format == "#,##0.000000"
        assert sheet["O2"].number_format == "#,##0.000000"
        assert sheet.column_dimensions["E"].width >= 24
    finally:
        loaded.close()
