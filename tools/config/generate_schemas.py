"""Genera o verifica los JSON Schema versionados de la configuración."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from licitacion_2025_02.domain.calendar_config import OperationalCalendarConfig
from licitacion_2025_02.domain.contract import ContractConfig
from licitacion_2025_02.domain.contractual_dimensions import ContractualDimensionEntry
from licitacion_2025_02.domain.packages import ExternalPackageConfig
from licitacion_2025_02.domain.reference_data import (
    CpiDatasetConfig,
    CpiObservation,
    ModulationFactor,
    ModulationRegistry,
)
from licitacion_2025_02.domain.tender import TenderSpecification
from licitacion_2025_02.domain.validation import ValidationPolicy
from licitacion_2025_02.infrastructure.paths import find_project_root

SCHEMAS: tuple[tuple[str, type[Any]], ...] = (
    ("contract.schema.json", ContractConfig),
    ("contractual_dimension_entry.schema.json", ContractualDimensionEntry),
    ("external_package.schema.json", ExternalPackageConfig),
    ("calendar_exceptions.schema.json", OperationalCalendarConfig),
    ("cpi_dataset.schema.json", CpiDatasetConfig),
    ("cpi_observation.schema.json", CpiObservation),
    ("modulation_registry.schema.json", ModulationRegistry),
    ("modulation_factor.schema.json", ModulationFactor),
    ("tender.schema.json", TenderSpecification),
    ("validation_policy.schema.json", ValidationPolicy),
)


def _payload(model: type[Any]) -> str:
    schema = model.model_json_schema(mode="validation")
    csv_fields = getattr(model, "csv_fields", None)
    schema_id = getattr(model, "schema_id", None)
    if callable(csv_fields) and isinstance(schema_id, str):
        schema["x-schema-id"] = schema_id
        schema["x-csv-column-order"] = list(csv_fields())
    return json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="No escribe; falla si un schema falta o está desactualizado.",
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    root = find_project_root(Path(__file__).resolve())
    destination = root / "config" / "schemas"
    destination.mkdir(parents=True, exist_ok=True)

    stale: list[str] = []
    for filename, model in SCHEMAS:
        path = destination / filename
        expected = _payload(model)
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != expected:
                stale.append(str(path.relative_to(root)))
            continue
        path.write_text(expected, encoding="utf-8")
        print(f"[OK] {path.relative_to(root)}")

    if stale:
        print("Schemas faltantes o desactualizados:")
        for item in stale:
            print(f"- {item}")
        return 1
    if args.check:
        print(f"[OK] {len(SCHEMAS)} schemas sincronizados")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
