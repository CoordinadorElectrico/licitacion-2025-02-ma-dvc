"""Regresión de orden de operaciones, empates y bandas del perfil 3dp."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.domain.contract import ContractConfig
from licitacion_2025_02.domain.ma import calculate_ma
from licitacion_2025_02.domain.models import MaBand
from licitacion_2025_02.domain.pricing import calculate_indexed_energy_price
from licitacion_2025_02.domain.rounding import CNE_3DP_POLICY, ParameterRoundingPolicy

ROOT = Path(__file__).resolve().parents[3]
POLICY = ParameterRoundingPolicy(policy_id=CNE_3DP_POLICY)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("323.8845", "323.885"),
        ("329.0745", "329.075"),
        ("1.2345", "1.235"),
        ("-1.2345", "-1.235"),
        ("1.2344", "1.234"),
        ("86.072", "86.072"),
        ("0", "0.000"),
    ],
)
def test_half_up_is_explicit_and_preserves_scale(raw: str, expected: str) -> None:
    result = POLICY.apply(Decimal(raw))
    assert format(result, "f") == expected


@pytest.mark.unit
@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_nonfinite_parameters_rejected(value: str) -> None:
    with pytest.raises(ValueError, match="finito"):
        POLICY.apply(Decimal(value))


@pytest.mark.unit
@pytest.mark.parametrize(
    "payload",
    [
        {"policy_id": "unknown"},
        {"decimal_places": 2},
        {"rounding_mode": "ROUND_HALF_EVEN"},
    ],
)
def test_unsupported_policy_rejected(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ParameterRoundingPolicy.model_validate(payload)


@pytest.mark.integration
@pytest.mark.parametrize("period", [f"2026{month:02}" for month in range(1, 10)])
def test_price_3dp_frozen_oracle(period: str) -> None:
    expected = json.loads((ROOT / "tests/golden/v0.5.1/pricing_expected.json").read_text())
    row = expected["periods"][period]
    project = load_project_configuration(ROOT)
    result = calculate_indexed_energy_price(project.contract, project.cpi_observations(), period)
    assert str(result.index_2_base) == row["index_base_applied"]
    assert str(result.index_2_current) == row["index_current_applied"]
    assert str(result.price_energy_usd_mwh) == row["price_energy_applied"]
    assert result.index_2_base_window.average == Decimal(row["index_base_raw"])
    assert result.index_2_current_window.average == Decimal(row["index_current_raw"])
    assert result.index_2_ratio == result.index_2_current / result.index_2_base
    rounding = result.as_dict()["rounding"]
    assert isinstance(rounding, dict)
    assert rounding["policy_id"] == CNE_3DP_POLICY


@pytest.mark.unit
def test_legacy_snapshot_without_new_section_stays_legacy() -> None:
    project = load_project_configuration(
        ROOT, contract_path=ROOT / "tests/golden/v0.5.0/contract.toml"
    )
    assert project.contract.rounding.enabled is False
    result = calculate_indexed_energy_price(project.contract, project.cpi_observations(), "202607")
    assert result.price_energy_usd_mwh == Decimal("100.0648837314014700680816567")
    assert "rounding" not in result.as_dict()
    assert project.contract.thresholds.lower_cap_usd_mwh == Decimal("25.8216")


@pytest.mark.unit
def test_one_times_pmme_is_not_reconstructed_from_half_pmme() -> None:
    project = load_project_configuration(ROOT)
    data = project.contract.model_dump()
    data["ma"]["pmme_usd_mwh"] = "86.073"
    contract = ContractConfig.model_validate(data)
    values = contract.thresholds.as_labelled_mapping()
    assert values["0.5x"] == Decimal("43.037")
    assert values["1.0x"] == Decimal("86.073")
    assert values["1.0x"] != values["0.5x"] / Decimal("0.5")


@pytest.mark.unit
def test_rounding_rejects_collapsed_thresholds() -> None:
    data = load_project_configuration(ROOT).contract.model_dump()
    data["ma"]["pmme_usd_mwh"] = "0.0001"
    with pytest.raises(ValueError, match="crecientes"):
        _ = ContractConfig.model_validate(data).thresholds


@pytest.mark.unit
@pytest.mark.parametrize(
    ("cmg", "band", "pci"),
    [
        ("25.8219", MaBand.LOWER_CAPPED, "25.822"),
        ("25.822", MaBand.LOWER_ACTIVE, "25.822"),
        ("25.8221", MaBand.LOWER_ACTIVE, "25.8221"),
        ("43.0359", MaBand.LOWER_ACTIVE, "43.0359"),
        ("43.036", MaBand.LOWER_ACTIVE, "43.036"),
        ("43.0361", MaBand.CENTRAL_NO_ADJUSTMENT, "100.065"),
        ("129.1079", MaBand.CENTRAL_NO_ADJUSTMENT, "100.065"),
        ("129.108", MaBand.UPPER_ACTIVE, "129.108"),
        ("129.1081", MaBand.UPPER_ACTIVE, "129.1081"),
        ("146.3219", MaBand.UPPER_ACTIVE, "146.3219"),
        ("146.322", MaBand.UPPER_ACTIVE, "146.322"),
        ("146.3221", MaBand.UPPER_CAPPED, "146.322"),
    ],
)
def test_effective_thresholds_are_applied_before_ma(cmg: str, band: MaBand, pci: str) -> None:
    thresholds = load_project_configuration(ROOT).contract.thresholds
    result = calculate_ma(cmg, Decimal("100.065"), thresholds)
    assert result.band == band
    assert result.pci_usd_mwh == Decimal(pci)
    assert result.mai_usd_mwh == Decimal(pci) - Decimal("100.065")
