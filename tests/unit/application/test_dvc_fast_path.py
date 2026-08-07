"""Paridad y contratos de la ruta intensiva DVC."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from licitacion_2025_02.application.dvc_engine import (
    aggregate_dvc_hour_records,
    calculate_dvc_interval_record,
)
from licitacion_2025_02.application.dvc_fast_path import (
    aggregate_dvc_hour_rows_fast,
    build_dvc_interval_rows_fast,
    compile_modulations,
)
from licitacion_2025_02.domain.artifacts import DVCIntervalV2
from licitacion_2025_02.domain.contract import DvcConfig, ZoneId

pytestmark = pytest.mark.unit

DVC_CONFIG = DvcConfig(
    kwh_per_mwh=Decimal("1000"),
    withdrawal_sign_multiplier=Decimal("-1"),
    reference_sum_tolerance=Decimal("1e-6"),
    factor_tolerance=Decimal("1e-9"),
    zero_energy_tolerance_mwh=Decimal("1e-12"),
)


def _operational(quarter: int, *, zone: str = "Z2") -> dict[str, object]:
    minute = (quarter - 1) * 15
    return {
        "fecha": "20260601",
        "hora": 1,
        "cuarto_hora": quarter,
        "timestamp_intervalo": f"2026-06-01T00:{minute:02d}",
        "fecha_operacional": "2026-06-01",
        "hora_operacional": 1,
        "hora_mes_operacional": 1,
        "intervalo_operacional": f"20260601_01_{quarter}",
        "timestamp_referencia": f"2026-06-01T00:{minute:02d}",
        "timestamp_referencia_ambigua": False,
        "zona": zone,
    }


def test_fast_interval_rows_match_reference_engine_exactly() -> None:
    energy_rows = [
        {
            **_operational(1),
            "barra_pto_compra": "ALTO JAHUEL 220",
            "energia_pto_compra_kwh": -1000.125,
            "source_rows_count": 3,
        },
        {
            **_operational(2),
            "barra_punto_compra": "ANCOA 220",
            "energia_punto_compra_kwh": "-250.5",
            "source_rows_count": 2,
        },
    ]
    mai = {
        "20260601_01_1": -20.25,
        "20260601_01_2": 0.0,
    }
    norm_to_fm = {
        "ALTO JAHUEL 220": 1.0811,
        "ANCOA 220": 0.9283,
    }
    display = {
        "ALTO JAHUEL 220": "ALTO JAHUEL 220",
        "ANCOA 220": "ANCOA 220",
    }
    compiled = compile_modulations(
        modulation_by_normalized_bar=norm_to_fm,
        display_by_normalized_bar=display,
        offer_factor=1.0811,
        dvc_config=DVC_CONFIG,
    )

    fast = build_dvc_interval_rows_fast(
        period="202606",
        zone="Z2",
        energy_rows=energy_rows,
        mai_by_interval=mai,
        compiled_modulations=compiled,
        methodology="15min_valoriza_luego_agrega",
        validate_first_rows=10,
        validate_every_rows=1,
    )

    expected: list[dict[str, object]] = []
    for row in energy_rows:
        interval_id = str(row["intervalo_operacional"])
        bar = str(row.get("barra_punto_compra", row.get("barra_pto_compra", "")))
        energy = row.get("energia_punto_compra_kwh", row.get("energia_pto_compra_kwh"))
        assert isinstance(energy, (Decimal, int, float, str))
        source_rows_count = row["source_rows_count"]
        assert isinstance(source_rows_count, int)
        record = calculate_dvc_interval_record(
            operational_fields={
                "fecha_operacional": row["fecha_operacional"],
                "hora_operacional": row["hora_operacional"],
                "cuarto_hora": row["cuarto_hora"],
                "hora_mes_operacional": row["hora_mes_operacional"],
                "intervalo_operacional": interval_id,
                "timestamp_referencia": row["timestamp_referencia"],
                "timestamp_referencia_ambigua": row["timestamp_referencia_ambigua"],
            },
            period="202606",
            zone=ZoneId.Z2,
            purchase_point=bar,
            purchase_point_energy_kwh=energy,
            purchase_point_modulation=norm_to_fm[bar],
            offer_point_modulation=1.0811,
            mai_usd_mwh=mai[interval_id],
            source_rows_count=source_rows_count,
            methodology="15min_valoriza_luego_agrega",
            dvc_config=DVC_CONFIG,
        )
        expected.append(record.to_csv_row())

    assert fast == expected
    assert all(DVCIntervalV2.model_validate(row) for row in fast)


def test_fast_hourly_aggregation_matches_reference_engine() -> None:
    rows: list[dict[str, object]] = []
    records: list[DVCIntervalV2] = []
    for zone, purchase_point in ((ZoneId.Z2, "ALTO JAHUEL 220"), (ZoneId.Z3, "CHARRÚA 220")):
        for quarter in range(1, 5):
            op = _operational(quarter, zone=zone.value)
            record = calculate_dvc_interval_record(
                operational_fields={
                    "fecha_operacional": date(2026, 6, 1),
                    "hora_operacional": 1,
                    "cuarto_hora": quarter,
                    "hora_mes_operacional": 1,
                    "intervalo_operacional": op["intervalo_operacional"],
                    "timestamp_referencia": op["timestamp_referencia"],
                    "timestamp_referencia_ambigua": False,
                },
                period="202606",
                zone=zone,
                purchase_point=purchase_point,
                purchase_point_energy_kwh=Decimal("-1000"),
                purchase_point_modulation=Decimal("1"),
                offer_point_modulation=Decimal("1"),
                mai_usd_mwh=Decimal("-10"),
                source_rows_count=1,
                methodology="15min_valoriza_luego_agrega",
                dvc_config=DVC_CONFIG,
            )
            records.append(record)
            rows.append(record.to_csv_row())

    expected_records = aggregate_dvc_hour_records(
        records,
        period="202606",
        hour_month_by_key={(date(2026, 6, 1), 1): 1},
        methodology="15min_valoriza_luego_agrega",
        dvc_config=DVC_CONFIG,
    )
    actual_rows, maeq_rows, metrics = aggregate_dvc_hour_rows_fast(
        period="202606",
        dvc_rows=rows,
        dvc_config=DVC_CONFIG,
        methodology="15min_valoriza_luego_agrega",
    )

    assert actual_rows == [record.to_csv_row() for record in expected_records]
    assert len(maeq_rows) == 1
    assert metrics["hours"] == 1
    assert metrics["dvc_total_usd"] == -80.0


def test_fast_interval_rejects_unknown_modulation_bar() -> None:
    compiled = compile_modulations(
        modulation_by_normalized_bar={"ALTO JAHUEL 220": 1.0},
        display_by_normalized_bar={"ALTO JAHUEL 220": "ALTO JAHUEL 220"},
        offer_factor=1.0,
        dvc_config=DVC_CONFIG,
    )
    with pytest.raises(ValueError, match="No existe fm"):
        build_dvc_interval_rows_fast(
            period="202606",
            zone="Z2",
            energy_rows=[
                {
                    **_operational(1),
                    "barra_pto_compra": "BARRA DESCONOCIDA 220",
                    "energia_pto_compra_kwh": -1,
                    "source_rows_count": 1,
                }
            ],
            mai_by_interval={"20260601_01_1": -10.0},
            compiled_modulations=compiled,
            methodology="metodo",
        )
