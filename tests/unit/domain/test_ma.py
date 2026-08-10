"""Pruebas exhaustivas de bordes del Mecanismo de Ajuste de Precios."""

from __future__ import annotations

from decimal import Decimal

import pytest

from licitacion_2025_02.domain.contract import MaThresholds
from licitacion_2025_02.domain.ma import calculate_ma
from licitacion_2025_02.domain.models import MaBand

THRESHOLDS = MaThresholds(
    lower_cap_usd_mwh=Decimal("25.8216"),
    lower_trigger_usd_mwh=Decimal("43.0360"),
    upper_trigger_usd_mwh=Decimal("129.1080"),
    upper_cap_usd_mwh=Decimal("146.3224"),
)
PRICE = Decimal("100")


@pytest.mark.unit
@pytest.mark.parametrize(
    ("cmg", "band", "pci"),
    [
        ("25", MaBand.LOWER_CAPPED, "25.8216"),
        ("25.8216", MaBand.LOWER_ACTIVE, "25.8216"),
        ("30", MaBand.LOWER_ACTIVE, "30"),
        ("43.0360", MaBand.LOWER_ACTIVE, "43.0360"),
        ("50", MaBand.CENTRAL_NO_ADJUSTMENT, "100"),
        ("129.1080", MaBand.UPPER_ACTIVE, "129.1080"),
        ("140", MaBand.UPPER_ACTIVE, "140"),
        ("146.3224", MaBand.UPPER_ACTIVE, "146.3224"),
        ("150", MaBand.UPPER_CAPPED, "146.3224"),
    ],
)
def test_ma_regulatory_boundaries(
    cmg: str,
    band: MaBand,
    pci: str,
) -> None:
    result = calculate_ma(cmg, PRICE, THRESHOLDS)

    assert result.band == band
    assert result.pci_usd_mwh == Decimal(pci)
    assert result.mai_usd_mwh == Decimal(pci) - PRICE
    assert result.price_energy_usd_mwh == PRICE
