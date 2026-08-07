"""Pruebas del motor streaming de retiros asignados."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from licitacion_2025_02.application.assigned_withdrawal_stream import (
    SerializedInterval,
    compile_interval_index,
    compile_owner_plans,
    stream_assigned_withdrawals,
)
from licitacion_2025_02.domain.artifacts import RetiroAsignadoIntervalV2
from licitacion_2025_02.domain.errors import DataContractError

DIAGNOSTIC_FIELDS = (
    "motivo",
    "nombre_barra",
    "tension",
    "clave",
    "Cuarto de Hora",
    "Fecha_Medicion",
    "fecha",
    "hora",
    "cuarto_hora",
    "timestamp_intervalo",
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "intervalo_operacional",
    "timestamp_referencia",
    "timestamp_referencia_ambigua",
    "descripcion",
    "medida_3",
    "Zona",
    "Nombre_Corto",
    "detalle",
)


def interval_index() -> tuple[SerializedInterval | None, ...]:
    return compile_interval_index(
        {
            1: {
                "fecha_operacional": "2026-06-01",
                "hora_operacional": 1,
                "cuarto_hora": 1,
                "hora_mes_operacional": 1,
                "intervalo_operacional": "20260601_01_1",
                "timestamp_referencia": "2026-06-01T00:00",
                "timestamp_referencia_ambigua": False,
            },
            2: {
                "fecha_operacional": "2026-06-01",
                "hora_operacional": 1,
                "cuarto_hora": 2,
                "hora_mes_operacional": 1,
                "intervalo_operacional": "20260601_01_2",
                "timestamp_referencia": "2026-06-01T00:15",
                "timestamp_referencia_ambigua": False,
            },
        },
        period="202606",
    )


def write_input(path: Path, rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, delimiter=";", lineterminator="\n")
        writer.writerow(
            [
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
        )
        writer.writerows(rows)


def test_streaming_engine_writes_canonical_exact_rows(tmp_path: Path) -> None:
    input_path = tmp_path / "input.csv"
    write_input(
        input_path,
        [
            [
                "ALCONES",
                "23",
                "KEY",
                "1",
                "2026-06-01 00:00:00",
                "DESC",
                "-41.107816",
                "Norte",
                "OWNER",
            ],
            [
                "ALCONES",
                "23",
                "KEY",
                "2",
                "2026-06-01 00:15:00",
                "DESC",
                "-40.000000",
                "Norte",
                "OWNER",
            ],
        ],
    )
    plans = compile_owner_plans(
        {"OWNER": {"zona_licitacion": "Z2", "metodo_asignacion": "DX"}},
        {"OWNER": 0.25},
        factor_tolerance="1e-9",
    )
    z2 = tmp_path / "z2.csv.tmp"
    z3 = tmp_path / "z3.csv.tmp"
    result = stream_assigned_withdrawals(
        input_path=input_path,
        output_z2_tmp=z2,
        output_z3_tmp=z3,
        diagnostic_tmp=None,
        output_fields=RetiroAsignadoIntervalV2.csv_fields(),
        diagnostic_fields=DIAGNOSTIC_FIELDS,
        owner_plans=plans,
        interval_index=interval_index(),
        delimiter=";",
        encoding="utf-8",
        progress_every_rows=0,
    )

    with z2.open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file, delimiter=";"))
    assert result.rows_read == 2
    assert result.rows_z2 == 2
    assert result.rows_z3 == 0
    assert result.diagnostic_rows == 0
    assert rows[0]["schema_version"] == "2.0.0"
    assert rows[0]["artifact_type"] == "assigned_withdrawal_interval"
    assert rows[0]["intervalo_operacional"] == "20260601_01_1"
    assert rows[0]["factor_asignacion"] == "0.25"
    assert rows[0]["energia_retiro_original_kwh"] == "-41.107816"
    assert rows[0]["energia_asignada_kwh"] == "-10.27695400"
    assert rows[0]["timestamp_referencia_ambigua"] == "false"
    RetiroAsignadoIntervalV2.model_validate(rows[0])


def test_streaming_engine_records_invalid_owner_without_partial_output(
    tmp_path: Path,
) -> None:
    input_path = tmp_path / "input.csv"
    write_input(
        input_path,
        [
            [
                "ALCONES",
                "23",
                "KEY",
                "1",
                "2026-06-01 00:00:00",
                "DESC",
                "-1",
                "Norte",
                "UNKNOWN",
            ]
        ],
    )
    z2 = tmp_path / "z2.csv.tmp"
    z3 = tmp_path / "z3.csv.tmp"
    diagnostic = tmp_path / "diagnostic.csv.tmp"
    result = stream_assigned_withdrawals(
        input_path=input_path,
        output_z2_tmp=z2,
        output_z3_tmp=z3,
        diagnostic_tmp=diagnostic,
        output_fields=RetiroAsignadoIntervalV2.csv_fields(),
        diagnostic_fields=DIAGNOSTIC_FIELDS,
        owner_plans={},
        interval_index=interval_index(),
        delimiter=";",
        encoding="utf-8",
        progress_every_rows=0,
    )
    assert result.rows_z2 == 0
    assert result.rows_z3 == 0
    assert result.diagnostic_rows == 1
    assert result.invalid_by_reason == {"nombre_corto_no_existe_en_maestro_o_factores": 1}


def test_compile_owner_plans_rejects_missing_factor() -> None:
    with pytest.raises(DataContractError, match="No existe factor"):
        compile_owner_plans(
            {"OWNER": {"zona_licitacion": "Z2", "metodo_asignacion": "DX"}},
            {},
            factor_tolerance="1e-9",
        )


def test_streaming_engine_samples_schema_validation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    input_path = tmp_path / "input.csv"
    rows = [
        [
            "ALCONES",
            "23",
            f"KEY_{index}",
            "1" if index % 2 == 0 else "2",
            "2026-06-01 00:00:00",
            "DESC",
            "-4",
            "Norte",
            "OWNER",
        ]
        for index in range(20)
    ]
    write_input(input_path, rows)
    plans = compile_owner_plans(
        {"OWNER": {"zona_licitacion": "Z2", "metodo_asignacion": "DX"}},
        {"OWNER": 0.25},
        factor_tolerance="1e-9",
    )
    calls = 0
    original = RetiroAsignadoIntervalV2.model_validate

    def tracked_validate(
        cls: type[RetiroAsignadoIntervalV2],
        value: object,
    ) -> RetiroAsignadoIntervalV2:
        del cls
        nonlocal calls
        calls += 1
        return original(value)

    monkeypatch.setattr(
        RetiroAsignadoIntervalV2,
        "model_validate",
        classmethod(tracked_validate),
    )
    result = stream_assigned_withdrawals(
        input_path=input_path,
        output_z2_tmp=tmp_path / "z2.csv.tmp",
        output_z3_tmp=tmp_path / "z3.csv.tmp",
        diagnostic_tmp=None,
        output_fields=RetiroAsignadoIntervalV2.csv_fields(),
        diagnostic_fields=DIAGNOSTIC_FIELDS,
        owner_plans=plans,
        interval_index=interval_index(),
        delimiter=";",
        encoding="utf-8",
        progress_every_rows=0,
        validate_first_rows=3,
        validate_every_rows=5,
    )

    assert calls == 7
    assert result.validated_sample_rows == 7


def test_streaming_engine_rejects_non_finite_energy(tmp_path: Path) -> None:
    input_path = tmp_path / "input.csv"
    write_input(
        input_path,
        [
            [
                "ALCONES",
                "23",
                "KEY",
                "1",
                "2026-06-01 00:00:00",
                "DESC",
                "NaN",
                "Norte",
                "OWNER",
            ]
        ],
    )
    plans = compile_owner_plans(
        {"OWNER": {"zona_licitacion": "Z2", "metodo_asignacion": "DX"}},
        {"OWNER": 0.25},
        factor_tolerance="1e-9",
    )
    result = stream_assigned_withdrawals(
        input_path=input_path,
        output_z2_tmp=tmp_path / "z2.csv.tmp",
        output_z3_tmp=tmp_path / "z3.csv.tmp",
        diagnostic_tmp=tmp_path / "diagnostic.csv.tmp",
        output_fields=RetiroAsignadoIntervalV2.csv_fields(),
        diagnostic_fields=DIAGNOSTIC_FIELDS,
        owner_plans=plans,
        interval_index=interval_index(),
        delimiter=";",
        encoding="utf-8",
        progress_every_rows=0,
    )

    assert result.rows_z2 == 0
    assert result.invalid_by_reason == {"medida_3_no_finita": 1}
