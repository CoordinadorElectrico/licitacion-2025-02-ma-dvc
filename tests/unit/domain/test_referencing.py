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


def test_reference_inputs_reject_empty_negative_and_missing_entries() -> None:
    with pytest.raises(DataContractError, match="no puede estar vacío"):
        apply_purchase_point_restrictions((ReferenceFactor(" ", Decimal("1")),))

    with pytest.raises(DataContractError, match="no puede ser negativo"):
        apply_purchase_point_restrictions((ReferenceFactor("A", Decimal("-0.1")),))

    with pytest.raises(DataContractError, match="no contiene entradas"):
        apply_purchase_point_restrictions(())


def test_reference_sum_and_restriction_catalog_are_strict() -> None:
    from licitacion_2025_02.domain.referencing import validate_reference_sum

    with pytest.raises(ValueError, match="no puede ser negativa"):
        validate_reference_sum(_entries(), tolerance="-0.1")

    with pytest.raises(DataContractError, match="debe ser uno"):
        validate_reference_sum((ReferenceFactor("A", Decimal("0.9")),))

    with pytest.raises(DataContractError, match="no contiene barras habilitadas"):
        apply_purchase_point_restrictions(_entries(), allowed_purchase_points={"", " "})


def test_distribution_rejects_only_zero_factors() -> None:
    with pytest.raises(DataContractError, match="no produjo energía"):
        distribute_by_reference_factor(
            "-100",
            (ReferenceFactor("A", Decimal("0")),),
        )
