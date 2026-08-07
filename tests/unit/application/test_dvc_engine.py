"""Pruebas del servicio de aplicación del motor DVC."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from licitacion_2025_02.application.dvc_engine import (
    aggregate_dvc_hour_records,
    calculate_dvc_interval_record,
    calculate_purchase_point_distribution,
)
from licitacion_2025_02.domain.contract import DvcConfig, ZoneId
from licitacion_2025_02.domain.referencing import ReferenceFactor

pytestmark = pytest.mark.unit

DVC_CONFIG = DvcConfig(
    kwh_per_mwh=Decimal("1000"),
    withdrawal_sign_multiplier=Decimal("-1"),
    reference_sum_tolerance=Decimal("1e-6"),
    factor_tolerance=Decimal("1e-9"),
    zero_energy_tolerance_mwh=Decimal("1e-12"),
)

OPERATIONAL = {
    "fecha_operacional": date(2026, 6, 1),
    "hora_operacional": 1,
    "cuarto_hora": 1,
    "hora_mes_operacional": 1,
    "intervalo_operacional": "20260601_01_1",
    "timestamp_referencia": "2026-06-01T00:00",
    "timestamp_referencia_ambigua": False,
}


def test_purchase_point_distribution_composes_fr_and_losses() -> None:
    result = calculate_purchase_point_distribution(
        assigned_energy_kwh="-100",
        reference_factors=(
            ReferenceFactor("A", Decimal("0.25")),
            ReferenceFactor("B", Decimal("0.75")),
        ),
        loss_factor="1.1",
        allowed_purchase_points=None,
        dvc_config=DVC_CONFIG,
    )

    assert [point.purchase_point_energy_kwh for point in result.points] == [
        Decimal("-27.500"),
        Decimal("-82.500"),
    ]


def test_dvc_record_and_hour_are_canonical() -> None:
    z2 = calculate_dvc_interval_record(
        operational_fields=OPERATIONAL,
        period="202606",
        zone=ZoneId.Z2,
        purchase_point="ALTO JAHUEL 220",
        purchase_point_energy_kwh="-1000",
        purchase_point_modulation="1",
        offer_point_modulation="1",
        mai_usd_mwh="-20",
        source_rows_count=1,
        methodology="15min_valoriza_luego_agrega",
        dvc_config=DVC_CONFIG,
    )
    z3 = z2.model_copy(
        update={
            "zona": ZoneId.Z3,
            "barra_punto_compra": "CHARRÚA 220",
            "dvc_usd": Decimal("-20"),
        }
    )

    hours = aggregate_dvc_hour_records(
        (z2, z3),
        period="202606",
        hour_month_by_key={(date(2026, 6, 1), 1): 1},
        methodology="15min_valoriza_luego_agrega",
        dvc_config=DVC_CONFIG,
    )

    assert len(hours) == 1
    assert hours[0].energia_equivalente_total_mwh == Decimal("2")
    assert hours[0].dvc_total_usd == Decimal("-40")
