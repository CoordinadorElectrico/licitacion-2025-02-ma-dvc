"""Pruebas de carga Pydantic desde TOML."""

from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.infrastructure.project_config import (
    load_contract_config,
    load_cpi_dataset_config,
    load_modulation_registry,
    load_operational_calendar_config,
)

ROOT = Path(__file__).resolve().parents[3]


def test_all_typed_configuration_files_load() -> None:
    contract = load_contract_config(ROOT / "config/contracts/licitacion_2025_02.toml")
    calendar = load_operational_calendar_config(ROOT / "config/calendar/exceptions.toml")
    cpi = load_cpi_dataset_config(ROOT / "config/references/cpi.toml")
    modulation = load_modulation_registry(ROOT / "config/references/modulation.toml")

    assert contract.contract_id == "licitacion_2025_02"
    assert calendar.calendar_id == "sen_operational_calendar_2026"
    assert cpi.series_id == "CUUR0000SA0"
    assert len(modulation.datasets) == 2
