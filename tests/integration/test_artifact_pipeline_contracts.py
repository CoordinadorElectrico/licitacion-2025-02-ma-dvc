"""Integración mínima de las fronteras productivas con schemas v2."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.domain.artifacts import (
    DVCHourV2,
    DVCIntervalV2,
    EnergiaPuntoCompraIntervalV2,
    RetiroAsignadoIntervalV2,
)
from licitacion_2025_02.infrastructure.artifact_io import read_artifact_csv
from licitacion_2025_02.steps.construir_energia_punto_compra_15min import (
    write_final_zone_output,
)
from licitacion_2025_02.steps.construir_retiros_asignados_15min import (
    build_output_row,
)
from licitacion_2025_02.steps.generar_reporte_dvc_excel import (
    build_dvc_15min_rows,
    build_hourly_rows,
)

pytestmark = [pytest.mark.artifact, pytest.mark.integration]

PROJECT = load_project_configuration(Path(__file__).resolve().parents[2])

INTERVAL_META = {
    "fecha": "20260601",
    "hora": 1,
    "cuarto_hora": 1,
    "timestamp_intervalo": "2026-06-01T00:00",
    "fecha_operacional": "2026-06-01",
    "hora_operacional": 1,
    "hora_mes_operacional": 1,
    "intervalo_operacional": "20260601_01_1",
    "timestamp_referencia": "2026-06-01T00:00",
    "timestamp_referencia_ambigua": False,
}


def test_assigned_withdrawal_boundary_returns_v2_row() -> None:
    row = build_output_row(
        source_row={
            "nombre_barra": "BARRA",
            "tension": "23",
            "clave": "CLAVE",
            "Cuarto de Hora": "1",
            "Fecha_Medicion": "2026-06-01 00:00:00",
            "descripcion": "DX",
            "medida_3": "-100",
            "Zona": "Norte Distribución",
            "Nombre_Corto": "SUM_X",
        },
        factor=0.25,
        zona_licitacion="Z2",
        metodo_asignacion="ASIGNACION_DX",
        interval_meta=INTERVAL_META,
        period="202606",
    )

    record = RetiroAsignadoIntervalV2.model_validate(row)
    assert record.energia_asignada_kwh == -25
    assert "medida_3" not in row


def test_purchase_point_boundary_writes_v2_csv(tmp_path: Path) -> None:
    path = tmp_path / "energy.csv"
    observed_intervals: dict[str, dict[str, object]] = {}
    energy_acc: dict[tuple[str, str], float] = {}
    count_acc: dict[tuple[str, str], int] = {}

    for quarter in range(1, 5):
        interval_key = f"20260601_01_{quarter}"
        interval_meta = {
            **INTERVAL_META,
            "cuarto_hora": quarter,
            "intervalo_operacional": interval_key,
            "timestamp_intervalo": f"2026-06-01T00:{(quarter - 1) * 15:02d}",
            "timestamp_referencia": f"2026-06-01T00:{(quarter - 1) * 15:02d}",
        }
        observed_intervals[interval_key] = interval_meta
        energy_acc[("ALTO JAHUEL 220", interval_key)] = -100.0
        count_acc[("ALTO JAHUEL 220", interval_key)] = 2

    result = write_final_zone_output(
        path,
        energy_acc=energy_acc,
        count_acc=count_acc,
        zone_code="Z2",
        observed_intervals=observed_intervals,
        expected_profile=None,
        period="202606",
    )

    records = read_artifact_csv(path, EnergiaPuntoCompraIntervalV2)
    assert result["filas_output"] == 4
    assert len(records) == 4
    assert {record.cuarto_hora for record in records} == {1, 2, 3, 4}
    assert all(record.barra_punto_compra == "ALTO JAHUEL 220" for record in records)


def test_dvc_boundaries_return_v2_rows() -> None:
    energy = [
        {
            **INTERVAL_META,
            "barra_pto_compra": "ALTO JAHUEL 220",
            "energia_pto_compra_kwh": -1000.0,
            "source_rows_count": 1,
        }
    ]
    dvc_z2 = build_dvc_15min_rows(
        period="202606",
        zona="Z2",
        energy_rows=energy,
        mai_by_interval={"20260601_01_1": -10.0},
        norm_to_fm={"ALTO JAHUEL 220": 1.0},
        norm_to_display={"ALTO JAHUEL 220": "ALTO JAHUEL 220"},
        fm_po=1.0,
        dvc_config=PROJECT.contract.dvc,
    )
    dvc_z3 = build_dvc_15min_rows(
        period="202606",
        zona="Z3",
        energy_rows=energy,
        mai_by_interval={"20260601_01_1": -10.0},
        norm_to_fm={"ALTO JAHUEL 220": 1.0},
        norm_to_display={"ALTO JAHUEL 220": "ALTO JAHUEL 220"},
        fm_po=1.0,
        dvc_config=PROJECT.contract.dvc,
    )

    assert DVCIntervalV2.model_validate(dvc_z2[0]).dvc_usd == -10
    hourly, _, _ = build_hourly_rows(
        period="202606",
        dvc_15min_rows=dvc_z2 + dvc_z3,
        dvc_config=PROJECT.contract.dvc,
    )
    record = DVCHourV2.model_validate(hourly[0])
    assert record.dvc_total_usd == -20
    assert record.intervalos_z2 == 1
    assert record.intervalos_z3 == 1
