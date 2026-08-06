"""Pruebas de serialización de modelos del motor MA."""

from __future__ import annotations

from decimal import Decimal

import pytest

from licitacion_2025_02.domain.models import MaBand, MaCalculationResult


@pytest.mark.unit
def test_ma_result_exposes_unambiguous_field_names() -> None:
    result = MaCalculationResult(
        cmg_usd_mwh=Decimal("41.03574"),
        price_energy_usd_mwh=Decimal("98.90311045648532"),
        pci_usd_mwh=Decimal("41.03574"),
        mai_usd_mwh=Decimal("-57.86737045648532"),
        band=MaBand.LOWER_ACTIVE,
    )

    payload = result.as_dict()

    assert "precio_contrato_usd_mwh" not in payload
    assert payload["precio_energia_indexado_usd_mwh"] == ("98.90311045648532")
    assert payload["pci_usd_mwh"] == "41.03574"
    assert payload["banda_ma"] == "inferior_activo"
