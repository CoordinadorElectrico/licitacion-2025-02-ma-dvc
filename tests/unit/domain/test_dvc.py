"""Pruebas del cálculo DVC intervalar y horario."""

from __future__ import annotations

from decimal import Decimal

import pytest

from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.dvc import (
    DvcIntervalContribution,
    aggregate_dvc_hour,
    calculate_dvc_interval,
    calculate_equivalent_ma,
    value_dvc,
)

pytestmark = pytest.mark.unit


def test_interval_calculation_applies_modulation_sign_and_mai() -> None:
    result = calculate_dvc_interval(
        purchase_point_energy_kwh="-1000",
        purchase_point_modulation="1.0811",
        offer_point_modulation="1.0811",
        mai_usd_mwh="-20",
    )

    assert result.modulation_factor == Decimal("1")
    assert result.equivalent_energy_mwh == Decimal("1")
    assert result.dvc_usd == Decimal("-20")
    assert value_dvc("1", "-20") == Decimal("-20")


def test_hourly_aggregation_sums_valued_intervals() -> None:
    result = aggregate_dvc_hour(
        (
            DvcIntervalContribution(
                zone=ZoneId.Z2,
                interval_id="20260601_01_1",
                equivalent_energy_mwh=Decimal("1"),
                dvc_usd=Decimal("-20"),
            ),
            DvcIntervalContribution(
                zone=ZoneId.Z3,
                interval_id="20260601_01_1",
                equivalent_energy_mwh=Decimal("2"),
                dvc_usd=Decimal("-10"),
            ),
        )
    )

    assert result.energy_total_mwh == Decimal("3")
    assert result.dvc_total_usd == Decimal("-30")
    assert result.equivalent_ma_z2_usd_mwh == Decimal("-20")
    assert result.equivalent_ma_z3_usd_mwh == Decimal("-5")


def test_equivalent_ma_is_none_for_zero_energy() -> None:
    assert calculate_equivalent_ma("0", "0") is None


def test_equivalent_ma_rejects_negative_zero_tolerance() -> None:
    with pytest.raises(ValueError, match="no puede ser negativa"):
        calculate_equivalent_ma("1", "1", zero_tolerance_mwh="-0.1")
