"""Pruebas de energía en punto de compra y energía equivalente."""

from __future__ import annotations

from decimal import Decimal

import pytest

from licitacion_2025_02.domain.energy import (
    DvcEnergyConvention,
    calculate_purchase_point_energy_kwh,
    convert_purchase_energy_to_equivalent_mwh,
)

pytestmark = pytest.mark.unit


def test_purchase_point_energy_applies_losses() -> None:
    assert calculate_purchase_point_energy_kwh("-25", "1.05") == Decimal("-26.25")


def test_equivalent_energy_centralizes_sign_and_units() -> None:
    result = convert_purchase_energy_to_equivalent_mwh("-1000", "1")

    assert result == Decimal("1")


def test_convention_is_configurable_for_similar_contracts() -> None:
    convention = DvcEnergyConvention(
        kwh_per_mwh=Decimal("1000"),
        withdrawal_sign_multiplier=Decimal("1"),
    )

    assert convert_purchase_energy_to_equivalent_mwh(
        "1000",
        "1",
        convention=convention,
    ) == Decimal("1")


def test_convention_rejects_non_sign_multiplier() -> None:
    with pytest.raises(ValueError, match="exactamente -1 o 1"):
        DvcEnergyConvention(withdrawal_sign_multiplier=Decimal("2"))


def test_convention_requires_positive_unit_conversion() -> None:
    with pytest.raises(ValueError, match="kwh_per_mwh"):
        DvcEnergyConvention(kwh_per_mwh=Decimal("0"))
