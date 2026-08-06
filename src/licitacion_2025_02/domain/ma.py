"""Motor puro del Mecanismo Especial de Ajuste de Precios."""

from __future__ import annotations

from decimal import Decimal

from .contract import MaThresholds
from .errors import MaCalculationError
from .models import MaBand, MaCalculationResult
from .units import DecimalLike, as_decimal


def classify_ma_band(
    cmg_usd_mwh: DecimalLike,
    thresholds: MaThresholds,
) -> MaBand:
    """Clasifica el CMg según los cinco casos regulatorios del mecanismo."""

    cmg = as_decimal(cmg_usd_mwh, field_name="cmg_usd_mwh")

    if cmg > thresholds.upper_cap_usd_mwh:
        return MaBand.UPPER_CAPPED

    if cmg >= thresholds.upper_trigger_usd_mwh:
        return MaBand.UPPER_ACTIVE

    if cmg > thresholds.lower_trigger_usd_mwh:
        return MaBand.CENTRAL_NO_ADJUSTMENT

    if cmg >= thresholds.lower_cap_usd_mwh:
        return MaBand.LOWER_ACTIVE

    return MaBand.LOWER_CAPPED


def calculate_pci(
    cmg_usd_mwh: DecimalLike,
    price_energy_usd_mwh: DecimalLike,
    thresholds: MaThresholds,
) -> tuple[Decimal, MaBand]:
    """Calcula PCi y la banda aplicada al intervalo."""

    cmg = as_decimal(cmg_usd_mwh, field_name="cmg_usd_mwh")
    price = as_decimal(
        price_energy_usd_mwh,
        field_name="precio_energia_indexado_usd_mwh",
    )

    if price <= 0:
        raise MaCalculationError("El precio de energía indexado debe ser mayor que cero.")

    band = classify_ma_band(cmg, thresholds)

    if band == MaBand.UPPER_CAPPED:
        return thresholds.upper_cap_usd_mwh, band

    if band == MaBand.UPPER_ACTIVE:
        return cmg, band

    if band == MaBand.CENTRAL_NO_ADJUSTMENT:
        return price, band

    if band == MaBand.LOWER_ACTIVE:
        return cmg, band

    return thresholds.lower_cap_usd_mwh, band


def calculate_ma(
    cmg_usd_mwh: DecimalLike,
    price_energy_usd_mwh: DecimalLike,
    thresholds: MaThresholds,
) -> MaCalculationResult:
    """Calcula PCi y MAi con precisión decimal y bordes explícitos."""

    cmg = as_decimal(cmg_usd_mwh, field_name="cmg_usd_mwh")
    price = as_decimal(
        price_energy_usd_mwh,
        field_name="precio_energia_indexado_usd_mwh",
    )
    pci, band = calculate_pci(cmg, price, thresholds)

    return MaCalculationResult(
        cmg_usd_mwh=cmg,
        price_energy_usd_mwh=price,
        pci_usd_mwh=pci,
        mai_usd_mwh=pci - price,
        band=band,
    )


__all__ = [
    "calculate_ma",
    "calculate_pci",
    "classify_ma_band",
]
