"""Pruebas de modulación entre puntos de compra y oferta."""

from __future__ import annotations

from decimal import Decimal

import pytest

from licitacion_2025_02.domain.errors import DataContractError
from licitacion_2025_02.domain.modulation import (
    apply_modulation,
    calculate_modulation_factor,
)

pytestmark = pytest.mark.unit


def test_modulation_factor_is_purchase_over_offer() -> None:
    factor = calculate_modulation_factor("1.0811", "1.0811")

    assert factor == Decimal("1")
    assert apply_modulation("-1000", factor) == Decimal("-1000")


def test_modulation_values_must_be_positive() -> None:
    with pytest.raises(DataContractError, match="mayor que cero"):
        calculate_modulation_factor("1", "0")
