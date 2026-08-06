#!/usr/bin/env python3
"""Genera y verifica JSON Schema de los artefactos tabulares productivos."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from licitacion_2025_02.domain.artifacts import ARTIFACT_MODELS, ArtifactModel
from licitacion_2025_02.infrastructure.paths import find_project_root

FILE_NAMES: dict[str, str] = {
    "ma_interval@2.0.0": "ma_interval_v2.schema.json",
    "assigned_withdrawal_interval@2.0.0": "assigned_withdrawal_interval_v2.schema.json",
    "purchase_point_energy_interval@2.0.0": "purchase_point_energy_interval_v2.schema.json",
    "dvc_interval@2.0.0": "dvc_interval_v2.schema.json",
    "dvc_hour@2.0.0": "dvc_hour_v2.schema.json",
}


def schema_payload(model_type: type[ArtifactModel]) -> dict[str, Any]:
    """Genera un schema autocontenido con metadatos institucionales."""

    payload = model_type.model_json_schema(mode="validation")
    payload["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    payload["$id"] = f"urn:coordinador:licitacion-2025-02:{model_type.schema_id}"
    payload["title"] = model_type.schema_id
    payload["x-artifact-type"] = model_type.artifact_type_value.value
    payload["x-schema-version"] = "2.0.0"
    payload["x-csv-column-order"] = list(model_type.csv_fields())
    return payload


def render_schema(model_type: type[ArtifactModel]) -> str:
    return json.dumps(schema_payload(model_type), ensure_ascii=False, indent=2) + "\n"


def schema_path(output_dir: Path, model_type: type[ArtifactModel]) -> Path:
    return output_dir / FILE_NAMES[model_type.schema_id]


def generate(output_dir: Path, *, check: bool) -> list[str]:
    differences: list[str] = []
    output_dir.mkdir(parents=True, exist_ok=True)

    for model_type in ARTIFACT_MODELS:
        destination = schema_path(output_dir, model_type)
        expected = render_schema(model_type)

        if check:
            if not destination.is_file():
                differences.append(f"FALTA {destination}")
                continue
            observed = destination.read_text(encoding="utf-8")
            if observed != expected:
                differences.append(f"DESACTUALIZADO {destination}")
        else:
            destination.write_text(expected, encoding="utf-8", newline="\n")

    return differences


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Genera o verifica JSON Schema de artefactos MA/DVC v2."
    )
    parser.add_argument("--check", action="store_true", help="No escribe; verifica sincronización.")
    parser.add_argument("--output-dir", default=None, help="Directorio alternativo de schemas.")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    root = find_project_root(Path(__file__).resolve().parent)
    output_dir = (
        Path(args.output_dir).resolve()
        if args.output_dir
        else (root / "config" / "schemas" / "artifacts").resolve()
    )
    differences = generate(output_dir, check=args.check)
    if differences:
        print("\n".join(differences))
        raise SystemExit(1)
    action = "sincronizados" if args.check else "generados"
    print(f"[OK] {len(ARTIFACT_MODELS)} schemas de artefactos {action}: {output_dir}")


if __name__ == "__main__":
    main()
