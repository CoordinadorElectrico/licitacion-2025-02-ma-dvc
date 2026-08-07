"""Convención contractual para construir energía equivalente de DVC."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .losses import apply_loss_factor
from .modulation import apply_modulation
from .units import DecimalLike, as_decimal


@dataclass(frozen=True, slots=True)
class DvcEnergyConvention:
    """Convención de signo y unidad utilizada en la energía equivalente."""

    kwh_per_mwh: Decimal = Decimal("1000")
    withdrawal_sign_multiplier: Decimal = Decimal("-1")

    def __post_init__(self) -> None:
        if self.kwh_per_mwh <= 0:
            raise ValueError("kwh_per_mwh debe ser mayor que cero.")
        if self.withdrawal_sign_multiplier not in {Decimal("-1"), Decimal("1")}:
            raise ValueError("withdrawal_sign_multiplier debe ser exactamente -1 o 1.")


DEFAULT_DVC_ENERGY_CONVENTION = DvcEnergyConvention()


def calculate_purchase_point_energy_kwh(
    referenced_energy_kwh: DecimalLike,
    loss_factor: DecimalLike,
) -> Decimal:
    """Calcula energía en punto de compra después de pérdidas."""

    return apply_loss_factor(referenced_energy_kwh, loss_factor)


def convert_purchase_energy_to_equivalent_mwh(
    purchase_point_energy_kwh: DecimalLike,
    modulation_factor: DecimalLike,
    *,
    convention: DvcEnergyConvention = DEFAULT_DVC_ENERGY_CONVENTION,
) -> Decimal:
    """Convierte energía de punto de compra a energía equivalente en MWh.

    La fórmula centralizada es:

    ``Eeq[MWh] = E_punto_compra[kWh] * fm_k/fm_PO / -1000``.
    """

    modulated_kwh = apply_modulation(purchase_point_energy_kwh, modulation_factor)
    return modulated_kwh * convention.withdrawal_sign_multiplier / convention.kwh_per_mwh


def convention_from_values(
    *,
    kwh_per_mwh: DecimalLike,
    withdrawal_sign_multiplier: DecimalLike,
) -> DvcEnergyConvention:
    """Construye una convención tipada desde configuración contractual."""

    return DvcEnergyConvention(
        kwh_per_mwh=as_decimal(kwh_per_mwh, field_name="kwh_per_mwh"),
        withdrawal_sign_multiplier=as_decimal(
            withdrawal_sign_multiplier,
            field_name="withdrawal_sign_multiplier",
        ),
    )


__all__ = [
    "DEFAULT_DVC_ENERGY_CONVENTION",
    "DvcEnergyConvention",
    "calculate_purchase_point_energy_kwh",
    "convention_from_values",
    "convert_purchase_energy_to_equivalent_mwh",
]
