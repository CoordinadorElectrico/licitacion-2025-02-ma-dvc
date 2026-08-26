"""Invariantes arquitectónicos de las dimensiones contractuales CNE."""

from __future__ import annotations

import json
from pathlib import Path

from licitacion_2025_02.domain.contractual_dimensions import ContractualDimensionEntry

ROOT = Path(__file__).resolve().parents[2]


def test_contractual_block_is_not_inferred_in_productive_modules() -> None:
    paths = (
        ROOT / "src/licitacion_2025_02/domain/contractual_dimensions.py",
        ROOT / "src/licitacion_2025_02/domain/contract_allocation.py",
        ROOT / "src/licitacion_2025_02/application/contract_allocation_service.py",
        ROOT / "src/licitacion_2025_02/infrastructure/contractual_dimensions.py",
    )
    forbidden = (
        '.endswith("_A")',
        '.endswith("_B")',
        '.endswith("_C")',
        'rsplit("_", 1)',
    )

    for path in paths:
        content = path.read_text(encoding="utf-8")
        for fragment in forbidden:
            assert fragment not in content, f"Inferencia de bloque detectada en {path}: {fragment}"


def test_contractual_dimension_schema_is_versioned_and_ordered() -> None:
    path = ROOT / "config/schemas/contractual_dimension_entry.schema.json"
    payload = json.loads(path.read_text(encoding="utf-8"))

    assert payload["x-schema-id"] == "contractual_dimension_entry@1.0.0"
    assert payload["x-csv-column-order"] == list(ContractualDimensionEntry.csv_fields())


def test_legacy_owner_master_remains_unchanged_and_separate() -> None:
    legacy = ROOT / "inputs/master/dvc/propietarios_objetivo_licitacion_2025_02.csv"
    dimensions = ROOT / "inputs/master/dvc/dimensiones_contractuales_licitacion_2025_02.csv"

    assert legacy.is_file()
    assert dimensions.is_file()
    assert legacy != dimensions
    assert "concesionaria_id" not in legacy.read_text(encoding="utf-8").splitlines()[0]
    assert "concesionaria_id" in dimensions.read_text(encoding="utf-8").splitlines()[0]
