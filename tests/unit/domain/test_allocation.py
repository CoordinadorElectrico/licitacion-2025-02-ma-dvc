"""Pruebas de asignación contractual de energía."""

from __future__ import annotations

from decimal import Decimal

import pytest

from licitacion_2025_02.domain.allocation import (
    assign_contract_energy,
    calculate_assignment,
    validate_assignment_factor,
)
from licitacion_2025_02.domain.errors import DataContractError

pytestmark = pytest.mark.unit


def test_assignment_preserves_balance_sign() -> None:
    result = calculate_assignment(Decimal("-100"), Decimal("0.25"))

    assert result.source_energy_kwh == Decimal("-100")
    assert result.assignment_factor == Decimal("0.25")
    assert result.assigned_energy_kwh == Decimal("-25.00")
    assert assign_contract_energy("-100", "0.25") == Decimal("-25.00")


def test_assignment_factor_rejects_out_of_range_values() -> None:
    with pytest.raises(DataContractError, match=r"rango \[0, 1\]"):
        validate_assignment_factor("1.01")

    with pytest.raises(DataContractError, match=r"rango \[0, 1\]"):
        validate_assignment_factor("-0.01")


def test_assignment_factor_uses_contractual_tolerance() -> None:
    assert validate_assignment_factor("1.0000005", tolerance="0.000001") == Decimal("1")

    with pytest.raises(DataContractError, match=r"rango \[0, 1\]"):
        calculate_assignment("-100", "1.0000005", tolerance="0.000000001")


def test_assignment_tolerance_must_be_non_negative_and_snaps_zero() -> None:
    with pytest.raises(ValueError, match="no puede ser negativa"):
        validate_assignment_factor("0.5", tolerance="-0.1")

    assert validate_assignment_factor("0.0000005", tolerance="0.000001") == Decimal("0")
