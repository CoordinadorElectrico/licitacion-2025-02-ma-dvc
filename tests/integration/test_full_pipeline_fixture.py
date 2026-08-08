"""Fixture sintético del encadenamiento asignación→FR→pérdidas→DVC."""

from __future__ import annotations

from decimal import Decimal

import pytest

from licitacion_2025_02.domain.allocation import calculate_assignment
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.dvc import (
    DvcIntervalContribution,
    aggregate_dvc_hour,
    calculate_dvc_interval,
)
from licitacion_2025_02.domain.energy import calculate_purchase_point_energy_kwh
from licitacion_2025_02.domain.referencing import (
    ReferenceFactor,
    apply_purchase_point_restrictions,
    distribute_by_reference_factor,
)

pytestmark = pytest.mark.integration


def test_small_fixture_preserves_energy_and_values_each_interval_before_aggregation() -> None:
    assignment = calculate_assignment("-4000", "0.50")
    restriction = apply_purchase_point_restrictions(
        (
            ReferenceFactor("ALTO JAHUEL 220", Decimal("0.60")),
            ReferenceFactor("CHENA 220", Decimal("0.40")),
        )
    )
    allocations = distribute_by_reference_factor(
        assignment.assigned_energy_kwh,
        restriction.entries,
    )

    contributions: list[DvcIntervalContribution] = []
    equivalent_energy = Decimal("0")
    dvc = Decimal("0")
    for quarter in range(1, 5):
        for allocation in allocations:
            purchase_energy = calculate_purchase_point_energy_kwh(
                allocation.energy_before_losses_kwh / 4,
                "1.02",
            )
            calculation = calculate_dvc_interval(
                purchase_point_energy_kwh=purchase_energy,
                purchase_point_modulation="1.05",
                offer_point_modulation="1.00",
                mai_usd_mwh="-20",
            )
            equivalent_energy += calculation.equivalent_energy_mwh
            dvc += calculation.dvc_usd
            contributions.append(
                DvcIntervalContribution(
                    zone=ZoneId.Z2,
                    interval_id=f"20260601_01_{quarter}",
                    equivalent_energy_mwh=calculation.equivalent_energy_mwh,
                    dvc_usd=calculation.dvc_usd,
                )
            )

    hourly = aggregate_dvc_hour(contributions)

    assert assignment.assigned_energy_kwh == Decimal("-2000.00")
    assert (
        sum(
            (item.energy_before_losses_kwh for item in allocations),
            start=Decimal("0"),
        )
        == assignment.assigned_energy_kwh
    )
    assert equivalent_energy == Decimal("2.1420000000")
    assert dvc == Decimal("-42.8400000000")
    assert hourly.interval_count_z2 == 4
    assert hourly.interval_count_z3 == 0
    assert hourly.energy_total_mwh == equivalent_energy
    assert hourly.dvc_total_usd == dvc
    assert hourly.equivalent_ma_z2_usd_mwh == Decimal("-20")
    assert hourly.equivalent_ma_z3_usd_mwh is None
