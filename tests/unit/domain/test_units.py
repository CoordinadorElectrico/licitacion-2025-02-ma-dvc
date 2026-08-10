"""Pruebas de unidades y precisión decimal."""

from __future__ import annotations

from decimal import Decimal

import pytest

from licitacion_2025_02.domain.errors import NumericParseError
from licitacion_2025_02.domain.units import (
    as_decimal,
    decimal_to_text,
    is_close,
    kwh_to_mwh,
    mwh_to_kwh,
    quantize_decimal,
)


def test_energy_unit_roundtrip() -> None:
    assert kwh_to_mwh("1234.5") == Decimal("1.2345")
    assert mwh_to_kwh(Decimal("1.2345")) == Decimal("1234.5000")


def test_decimal_parsing_and_quantization() -> None:
    assert as_decimal("1,25") == Decimal("1.25")
    assert as_decimal(1.25) == Decimal("1.25")
    assert quantize_decimal("1.235", 2) == Decimal("1.24")


def test_decimal_to_text_avoids_exponential_zero() -> None:
    assert decimal_to_text(Decimal("0E-26")) == "0"
    assert decimal_to_text(Decimal("146.3224")) == "146.3224"


def test_is_close_uses_explicit_absolute_tolerance() -> None:
    assert is_close("1", "1.0000000005", absolute_tolerance="1e-9")
    assert not is_close("1", "1.0001", absolute_tolerance="1e-9")


@pytest.mark.parametrize("value", ["", "not-a-number", True])
def test_decimal_rejects_invalid_values(value: object) -> None:
    with pytest.raises(NumericParseError):
        as_decimal(value)  # type: ignore[arg-type]


def test_negative_tolerance_is_rejected() -> None:
    with pytest.raises(ValueError, match="tolerancia"):
        is_close(1, 1, absolute_tolerance="-1")
