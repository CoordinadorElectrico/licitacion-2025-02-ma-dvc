"""Pruebas del modelo contractual tipado."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from licitacion_2025_02.domain.contract import ContractConfig, ZoneId
from licitacion_2025_02.infrastructure.project_config import load_contract_config

ROOT = Path(__file__).resolve().parents[3]
CONTRACT_PATH = ROOT / "config" / "contracts" / "licitacion_2025_02.toml"


def test_contract_parameters_and_derived_thresholds() -> None:
    contract = load_contract_config(CONTRACT_PATH)

    assert contract.contract_id == "licitacion_2025_02"
    assert contract.price_base_usd_mwh == Decimal("98.699")
    assert contract.indexation.coefficient_a1 == Decimal("0")
    assert contract.indexation.coefficient_a2 == Decimal("1")
    assert contract.indexation.window_months == 6
    assert contract.indexation.lag_months == 3
    assert contract.ma.pmme_usd_mwh == Decimal("86.072")
    assert contract.dvc.kwh_per_mwh == Decimal("1000")
    assert contract.dvc.withdrawal_sign_multiplier == Decimal("-1")
    assert contract.dvc.reference_sum_tolerance == Decimal("0.000001")
    assert contract.dvc.factor_tolerance == Decimal("0.000000001")
    assert contract.dvc.zero_energy_tolerance_mwh == Decimal("0.000000000001")
    assert contract.thresholds.lower_cap_usd_mwh == Decimal("25.8216")
    assert contract.thresholds.lower_trigger_usd_mwh == Decimal("43.0360")
    assert contract.thresholds.upper_trigger_usd_mwh == Decimal("129.1080")
    assert contract.thresholds.upper_cap_usd_mwh == Decimal("146.3224")


def test_contract_offer_points_are_unambiguous() -> None:
    contract = load_contract_config(CONTRACT_PATH)

    z2 = contract.offer_point(ZoneId.Z2)
    z3 = contract.offer_point("z3")
    assert (z2.source_bar_name, z2.tension_kv) == ("A.JAHUEL", 220)
    assert (z3.source_bar_name, z3.tension_kv) == ("CHARRUA", 220)
    assert z2.modulation_bar_name == "ALTO JAHUEL 220"
    assert z3.modulation_bar_name == "CHARRÚA 220"


def test_contract_rejects_coefficients_that_do_not_sum_one() -> None:
    contract = load_contract_config(CONTRACT_PATH)
    payload = contract.model_dump()
    payload["indexation"]["coefficient_a1"] = Decimal("0.2")

    with pytest.raises(ValidationError, match="sumar exactamente 1"):
        ContractConfig.model_validate(payload)


def test_contract_rejects_invalid_withdrawal_sign_multiplier() -> None:
    contract = load_contract_config(CONTRACT_PATH)
    payload = contract.model_dump()
    payload["dvc"]["withdrawal_sign_multiplier"] = Decimal("2")

    with pytest.raises(ValidationError, match="exactamente -1 o 1"):
        ContractConfig.model_validate(payload)
