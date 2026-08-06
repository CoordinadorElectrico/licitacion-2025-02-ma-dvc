"""Pruebas de selección por vigencia de referencias oficiales."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from licitacion_2025_02.domain.reference_data import ModulationRegistry
from licitacion_2025_02.infrastructure.project_config import load_modulation_registry

ROOT = Path(__file__).resolve().parents[3]
REGISTRY_PATH = ROOT / "config" / "references" / "modulation.toml"


def test_modulation_registry_selects_dataset_by_period() -> None:
    registry = load_modulation_registry(REGISTRY_PATH)

    assert registry.select("2026-01").dataset_id == "modulation_energy_ds_20t_2025"
    assert registry.select("2026-03").dataset_id == "modulation_energy_ds_20t_2025"
    assert registry.select("2026-04").dataset_id == "modulation_energy_ds_4t_2026"
    assert registry.select("2026-12").dataset_id == "modulation_energy_ds_4t_2026"


def test_modulation_registry_rejects_overlapping_validities() -> None:
    registry = load_modulation_registry(REGISTRY_PATH)
    payload = registry.model_dump()
    payload["datasets"][1]["effective_from"] = payload["datasets"][0]["effective_to"]

    with pytest.raises(ValidationError, match="se superponen"):
        ModulationRegistry.model_validate(payload)
