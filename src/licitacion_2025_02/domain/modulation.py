"""Reglas puras de modulación entre punto de compra y punto de oferta."""

from __future__ import annotations

from decimal import Decimal

from .errors import DataContractError
from .units import DecimalLike, as_decimal


def validate_modulation_value(value: DecimalLike, *, field_name: str) -> Decimal:
    """Valida un factor de modulación estrictamente positivo."""

    parsed = as_decimal(value, field_name=field_name)
    if parsed <= 0:
        raise DataContractError(f"{field_name} debe ser mayor que cero: observado={parsed}.")
    return parsed


def calculate_modulation_factor(
    purchase_point_factor: DecimalLike,
    offer_point_factor: DecimalLike,
) -> Decimal:
    """Calcula el cociente ``fm_punto_compra / fm_punto_oferta``."""

    purchase = validate_modulation_value(
        purchase_point_factor,
        field_name="fm_punto_compra",
    )
    offer = validate_modulation_value(
        offer_point_factor,
        field_name="fm_punto_oferta",
    )
    return purchase / offer


def apply_modulation(
    energy_kwh: DecimalLike,
    modulation_factor: DecimalLike,
) -> Decimal:
    """Aplica el factor de modulación a una energía expresada en kWh."""

    energy = as_decimal(energy_kwh, field_name="energia_punto_compra_kwh")
    factor = validate_modulation_value(
        modulation_factor,
        field_name="factor_modulacion",
    )
    return energy * factor


__all__ = [
    "apply_modulation",
    "calculate_modulation_factor",
    "validate_modulation_value",
]
