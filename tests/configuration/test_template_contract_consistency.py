"""Control de coherencia entre la plantilla vigente y el contrato canónico."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from openpyxl import load_workbook

from licitacion_2025_02.infrastructure.project_config import load_contract_config

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.configuration
def test_template_fixed_parameters_match_typed_contract() -> None:
    contract = load_contract_config(ROOT / "config/contracts/licitacion_2025_02.toml")
    workbook = load_workbook(
        ROOT / "templates/ma/MA_Licitacion2025_02_template.xlsx",
        read_only=True,
        data_only=False,
    )

    price_sheet = workbook["Precio"]
    mechanism_sheet = workbook["Mecanismo_Ajuste_Precios"]

    offered_prices = {
        Decimal(str(price_sheet.cell(row=row, column=7).value)) for row in range(6, 10)
    }
    assert offered_prices == {contract.price_base_usd_mwh}
    assert Decimal(str(price_sheet["C19"].value)) == contract.indexation.coefficient_a1
    assert Decimal(str(price_sheet["C20"].value)) == contract.indexation.coefficient_a2
    assert price_sheet["C27"].value.date() == contract.proposal_date
    assert Decimal(str(mechanism_sheet["E27"].value)) == contract.ma.pmme_usd_mwh
