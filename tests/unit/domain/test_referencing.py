"""Pruebas de distribución y restricciones de factores FR."""

from __future__ import annotations

from decimal import Decimal

import pytest

from licitacion_2025_02.domain.errors import DataContractError
from licitacion_2025_02.domain.referencing import (
    ReferenceFactor,
    apply_purchase_point_restrictions,
    distribute_by_reference_factor,
)

pytestmark = pytest.mark.unit


def _entries() -> tuple[ReferenceFactor, ...]:
    return (
        ReferenceFactor("A", Decimal("0.25")),
        ReferenceFactor("B", Decimal("0.75")),
    )


def test_unrestricted_distribution_preserves_factors() -> None:
    restriction = apply_purchase_point_restrictions(_entries())
    allocations = distribute_by_reference_factor("-100", restriction.entries)

    assert restriction.restriction_applied is False
    assert restriction.adjusted_sum == Decimal("1.00")
    assert [(item.purchase_point, item.energy_before_losses_kwh) for item in allocations] == [
        ("A", Decimal("-25.00")),
        ("B", Decimal("-75.00")),
    ]


def test_restriction_renormalizes_enabled_purchase_points() -> None:
    restriction = apply_purchase_point_restrictions(
        _entries(),
        allowed_purchase_points={"A"},
    )

    assert restriction.restriction_applied is True
    assert restriction.enabled_sum == Decimal("0.25")
    assert restriction.adjusted_sum == Decimal("1")
    assert restriction.entries[0].adjusted_factor == Decimal("1")
    assert restriction.entries[1].adjusted_factor == Decimal("0")


def test_restriction_rejects_catalog_without_positive_fr() -> None:
    with pytest.raises(DataContractError, match="factores positivos"):
        apply_purchase_point_restrictions(
            _entries(),
            allowed_purchase_points={"C"},
        )
