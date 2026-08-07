"""Aplicación determinística de factores de pérdidas zonales."""

from __future__ import annotations

from decimal import Decimal

from .errors import DataContractError
from .units import DecimalLike, as_decimal


def validate_loss_factor(value: DecimalLike) -> Decimal:
    """Valida un factor de pérdidas estrictamente positivo."""

    factor = as_decimal(value, field_name="factor_perdidas")
    if factor <= 0:
        raise DataContractError(f"factor_perdidas debe ser mayor que cero: observado={factor}.")
    return factor


def apply_loss_factor(
    energy_before_losses_kwh: DecimalLike,
    loss_factor: DecimalLike,
) -> Decimal:
    """Lleva energía referenciada a punto de compra aplicando pérdidas."""

    energy = as_decimal(
        energy_before_losses_kwh,
        field_name="energia_antes_perdidas_kwh",
    )
    return energy * validate_loss_factor(loss_factor)


__all__ = ["apply_loss_factor", "validate_loss_factor"]
