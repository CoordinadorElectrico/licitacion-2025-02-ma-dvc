"""Regresión del precio indexado aprobado para enero-junio de 2026."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from licitacion_2025_02.application.project_configuration import (
    load_project_configuration,
)
from licitacion_2025_02.domain.pricing import calculate_indexed_energy_price

EXPECTED_PRICES = {
    "2026-01": Decimal("98.90311045648531351899806106"),
    "2026-02": Decimal("99.03852156332213699464796077"),
    "2026-03": Decimal("99.11461067980967084829692588"),
    "2026-04": Decimal("99.22693513576313676486914229"),
    "2026-05": Decimal("99.37009275680364754511022925"),
    "2026-06": Decimal("99.64596039749153820137402574"),
}


@pytest.mark.integration
@pytest.mark.parametrize(
    ("period", "expected"),
    EXPECTED_PRICES.items(),
)
def test_indexed_price_2026s1(
    period: str,
    expected: Decimal,
) -> None:
    root = Path(__file__).resolve().parents[2]
    project = load_project_configuration(
        root, contract_path=root / "tests/golden/v0.5.0/contract.toml"
    )
    result = calculate_indexed_energy_price(
        project.contract,
        project.cpi_observations(),
        period,
    )

    assert abs(result.price_energy_usd_mwh - expected) < Decimal("1e-24")
