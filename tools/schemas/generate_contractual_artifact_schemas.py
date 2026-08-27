#!/usr/bin/env python3
"""Genera y verifica JSON Schema de los artefactos contractuales CNE v1."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from licitacion_2025_02.domain.contractual_artifacts import (
    AssignedWithdrawalContractV1,
    ContractPortionV1,
    ContractualArtifact,
    DVCContractIntervalV1,
    PurchasePointContractEnergyV1,
)
from licitacion_2025_02.infrastructure.paths import find_project_root

MODELS: tuple[type[ContractualArtifact], ...] = (
    ContractPortionV1,
    AssignedWithdrawalContractV1,
    PurchasePointContractEnergyV1,
    DVCContractIntervalV1,
)

FILE_NAMES: dict[str, str] = {
    "contract_portion@1.0.0": "contract_portion_v1.schema.json",
    "assigned_withdrawal_contract_interval@1.0.0": (
        "assigned_withdrawal_contract_interval_v1.schema.json"
    ),
    "purchase_point_contract_energy_interval@1.0.0": (
        "purchase_point_contract_energy_interval_v1.schema.json"
    ),
    "dvc_contract_interval@1.0.0": "dvc_contract_interval_v1.schema.json",
}


def schema_payload(model_type: type[ContractualArtifact]) -> dict[str, Any]:
    payload = model_type.model_json_schema(mode="validation")
    artifact_type_default = model_type.model_fields["artifact_type"].default
    payload["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    payload["$id"] = f"urn:coordinador:licitacion-2025-02:{model_type.schema_id}"
    payload["title"] = model_type.schema_id
    payload["x-artifact-type"] = str(artifact_type_default)
    payload["x-schema-version"] = "1.0.0"
    payload["x-csv-column-order"] = list(model_type.csv_fields())
    return payload


def render_schema(model_type: type[ContractualArtifact]) -> str:
    return json.dumps(schema_payload(model_type), ensure_ascii=False, indent=2) + "\n"


def generate(output_dir: Path, *, check: bool) -> list[str]:
    differences: list[str] = []
    output_dir.mkdir(parents=True, exist_ok=True)
    for model_type in MODELS:
        destination = output_dir / FILE_NAMES[model_type.schema_id]
        expected = render_schema(model_type)
        if check:
            if not destination.is_file():
                differences.append(f"FALTA {destination}")
            elif destination.read_text(encoding="utf-8") != expected:
                differences.append(f"DESACTUALIZADO {destination}")
        else:
            destination.write_text(expected, encoding="utf-8", newline="\n")
    return differences


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output-dir", default=None)
    args = parser.parse_args()
    root = find_project_root(Path(__file__).resolve().parent)
    output_dir = (
        Path(args.output_dir).resolve()
        if args.output_dir
        else (root / "config" / "schemas" / "artifacts" / "contractual").resolve()
    )
    differences = generate(output_dir, check=args.check)
    if differences:
        print("\n".join(differences))
        raise SystemExit(1)
    action = "sincronizados" if args.check else "generados"
    print(f"[OK] {len(MODELS)} schemas contractuales {action}: {output_dir}")


if __name__ == "__main__":
    main()
