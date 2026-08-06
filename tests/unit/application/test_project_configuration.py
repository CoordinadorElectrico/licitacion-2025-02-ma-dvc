"""Pruebas del agregado de configuración de aplicación."""

from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.application.project_configuration import (
    load_project_configuration,
)

ROOT = Path(__file__).resolve().parents[3]


def test_project_configuration_integrates_contract_calendar_and_references() -> None:
    project = load_project_configuration(ROOT)

    assert project.contract.contract_id == "licitacion_2025_02"
    assert project.expected_calendar_profile("2026-04")["expected_operational_hours"] == 721
    assert project.modulation_dataset("2026-03").dataset_id.endswith("20t_2025")
    assert project.modulation_dataset("2026-04").dataset_id.endswith("4t_2026")
    assert len(project.cpi_observations()) == 15
    assert len(project.modulation_factors("2026-06")) == 23
