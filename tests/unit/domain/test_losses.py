"""Pruebas de factores de pérdidas."""

from __future__ import annotations

from decimal import Decimal

import pytest

from licitacion_2025_02.domain.errors import DataContractError
from licitacion_2025_02.domain.losses import apply_loss_factor

pytestmark = pytest.mark.unit


def test_loss_factor_multiplies_referenced_energy() -> None:
    assert apply_loss_factor("-25", "1.05") == Decimal("-26.25")


def test_loss_factor_must_be_positive() -> None:
    with pytest.raises(DataContractError, match="mayor que cero"):
        apply_loss_factor("-25", "0")
