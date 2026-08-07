"""Paridad exacta entre la referencia v2 y el motor streaming optimizado."""

from __future__ import annotations

import csv
from pathlib import Path

from licitacion_2025_02.application.assigned_withdrawal_stream import (
    compile_interval_index,
    compile_owner_plans,
    stream_assigned_withdrawals,
)
from licitacion_2025_02.domain.artifacts import RetiroAsignadoIntervalV2
from licitacion_2025_02.steps.construir_retiros_asignados_15min import (
    DIAGNOSTIC_FIELDS,
    build_month_operational_index,
    build_output_row,
)


def test_streaming_rows_match_reference_builder_exactly(tmp_path: Path) -> None:
    period = "202606"
    month_index = build_month_operational_index(period=period, calendar_config={})
    input_path = tmp_path / "retiros.csv"
    source_rows: list[dict[str, str]] = []

    with input_path.open("w", encoding="utf-8", newline="") as file:
        fieldnames = [
            "nombre_barra",
            "tension",
            "clave",
            "Cuarto de Hora",
            "Fecha_Medicion",
            "descripcion",
            "medida_3",
            "Zona",
            "Nombre_Corto",
        ]
        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames,
            delimiter=";",
            lineterminator="\n",
        )
        writer.writeheader()
        for index in range(1, 101):
            row = {
                "nombre_barra": "ALCONES",
                "tension": "23",
                "clave": f"KEY_{index:03d}",
                "Cuarto de Hora": str(index),
                "Fecha_Medicion": "2026-06-01 00:00:00",
                "descripcion": "PARIDAD",
                "medida_3": f"-{index}.123456",
                "Zona": "Norte Distribución",
                "Nombre_Corto": "OWNER",
            }
            source_rows.append(row)
            writer.writerow(row)

    plans = compile_owner_plans(
        {"OWNER": {"zona_licitacion": "Z2", "metodo_asignacion": "DX"}},
        {"OWNER": 0.333333333},
        factor_tolerance="1e-9",
    )
    output_path = tmp_path / "z2.csv.tmp"
    stream_assigned_withdrawals(
        input_path=input_path,
        output_z2_tmp=output_path,
        output_z3_tmp=tmp_path / "z3.csv.tmp",
        diagnostic_tmp=None,
        output_fields=RetiroAsignadoIntervalV2.csv_fields(),
        diagnostic_fields=DIAGNOSTIC_FIELDS,
        owner_plans=plans,
        interval_index=compile_interval_index(month_index, period=period),
        delimiter=";",
        encoding="utf-8",
        progress_every_rows=0,
    )

    with output_path.open(encoding="utf-8", newline="") as file:
        observed = list(csv.DictReader(file, delimiter=";"))

    expected = [
        {
            key: str(value)
            for key, value in build_output_row(
                source_row=row,
                factor=0.333333333,
                zona_licitacion="Z2",
                metodo_asignacion="DX",
                interval_meta=month_index[index],
                period=period,
                factor_tolerance="1e-9",
            ).items()
        }
        for index, row in enumerate(source_rows, start=1)
    ]

    assert observed == expected
