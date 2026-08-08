"""Pruebas unitarias de la especificación parametrizable de licitaciones."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.domain.tender import (
    TenderProcessType,
    TenderSpecification,
)
from licitacion_2025_02.infrastructure.config import load_toml_object

ROOT = Path(__file__).resolve().parents[3]


def _load(path: Path) -> TenderSpecification:
    return TenderSpecification.model_validate(load_toml_object(path))


def test_2025_02_profile_enables_exceptional_ma_and_dvc() -> None:
    profile = _load(ROOT / "config" / "tenders" / "licitacion_2025_02.toml")

    assert profile.process_type is TenderProcessType.EXCEPTIONAL_SHORT_TERM_135_QUINQUIES
    assert profile.capabilities.ma_enabled is True
    assert profile.capabilities.dvc_enabled is True
    assert profile.zone_ids == ("Z2", "Z3")
    assert set(profile.offer_point_ids) == {"alto_jahuel_220", "charrua_220"}
    assert {offer.offer_id for offer in profile.offers} == {"A_B", "C_B"}


def test_2026_01_example_supports_four_zones_and_independent_offers() -> None:
    profile = _load(ROOT / "config" / "tenders" / "examples" / "licitacion_2026_01.example.toml")

    assert profile.process_type is TenderProcessType.REGULAR
    assert profile.capabilities.ma_enabled is False
    assert profile.capabilities.dvc_enabled is False
    assert profile.zone_ids == ("Z1", "Z2", "Z3", "Z4")
    assert all(offer.independent for offer in profile.offers)
    assert {offer.offer_id for offer in profile.offers} == {"A", "B", "C"}


def test_regular_process_cannot_enable_ma_dvc() -> None:
    payload = load_toml_object(
        ROOT / "config" / "tenders" / "examples" / "licitacion_2026_01.example.toml"
    )
    capabilities = payload["capabilities"]
    assert isinstance(capabilities, dict)
    capabilities["ma_enabled"] = True
    capabilities["dvc_enabled"] = True
    energy = payload["energy_transformation"]
    assert isinstance(energy, dict)
    energy["dvc_enabled"] = True
    energy["formula_dvc"] = "DVC15 = Eeq * MAi"

    with pytest.raises(ValueError, match="proceso excepcional"):
        TenderSpecification.model_validate(payload)
