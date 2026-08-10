"""Pruebas de integridad y lectura de datasets oficiales."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.domain.errors import ReferenceIntegrityError
from licitacion_2025_02.infrastructure.project_config import (
    load_cpi_dataset_config,
    load_modulation_registry,
)
from licitacion_2025_02.infrastructure.reference_repository import (
    load_cpi_observations,
    load_modulation_factors,
)

ROOT = Path(__file__).resolve().parents[3]


def test_reference_datasets_validate_hashes_and_records() -> None:
    cpi_config = load_cpi_dataset_config(ROOT / "config/references/cpi.toml")
    registry = load_modulation_registry(ROOT / "config/references/modulation.toml")

    cpi = load_cpi_observations(ROOT, cpi_config)
    modulation = load_modulation_factors(ROOT, registry.select("2026-06"))

    assert len(cpi) == 15
    assert cpi[0].month.isoformat() == "2025-04-01"
    assert cpi[-1].month.isoformat() == "2026-06-01"
    assert len(modulation) == 23
    factors = {factor.canonical_key: factor.factor_energy for factor in modulation}
    assert str(factors[("ALTO JAHUEL", 220)]) == "1.0811"
    assert str(factors[("CHARRÚA", 220)]) == "0.9392"


def test_reference_repository_rejects_hash_mismatch() -> None:
    config = load_cpi_dataset_config(ROOT / "config/references/cpi.toml")
    altered = config.model_copy(update={"sha256": "0" * 64})

    with pytest.raises(ReferenceIntegrityError, match="no coincide"):
        load_cpi_observations(ROOT, altered)
