"""Consistencia entre contrato productivo y entidad licitación."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.application.project_configuration import (
    load_project_configuration,
)

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.configuration


def test_contract_and_tender_profile_are_consistent() -> None:
    project = load_project_configuration(ROOT)

    assert project.tender.tender_id == project.contract.contract_id
    assert project.tender.supply_start == project.contract.supply_start
    assert project.tender.supply_end == project.contract.supply_end
    assert project.tender.award is not None
    assert project.tender.award.supplier_id == project.contract.supplier_id
    assert project.tender.award.price_usd_mwh == project.contract.price_base_usd_mwh
    assert project.tender.capabilities.ma_enabled is True
    assert project.tender.capabilities.dvc_enabled is True


def test_contract_offer_points_match_tender_offer_points() -> None:
    project = load_project_configuration(ROOT)
    configured = {
        point.official_name.casefold().replace(" kV".casefold(), "")
        for point in project.tender.electrical_points
        if "offer" in {role.value for role in point.roles}
    }
    contract_points = {
        point.modulation_bar_name.casefold() for point in project.contract.offer_points
    }

    assert contract_points == configured
