#!/usr/bin/env python3
"""Genera y verifica JSON Schema de corridas, publicaciones y verificaciones."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from licitacion_2025_02.domain.batches import BatchManifest, RangePackageManifest, RunAliasIndex
from licitacion_2025_02.domain.lifecycle import (
    EconomicValidationRecord,
    PackageRecord,
    PerformanceAssessmentRecord,
    PublicationEligibilityDecision,
    RunManifestV2,
)
from licitacion_2025_02.domain.packages import OfficialPackageManifest
from licitacion_2025_02.domain.runs import (
    PublicationRecord,
    RunManifest,
    VerificationReport,
)
from licitacion_2025_02.infrastructure.paths import find_project_root

type RunSchemaModel = type[BaseModel]

MODELS: tuple[RunSchemaModel, ...] = (
    RunManifest,
    RunManifestV2,
    BatchManifest,
    RunAliasIndex,
    RangePackageManifest,
    EconomicValidationRecord,
    PerformanceAssessmentRecord,
    PublicationEligibilityDecision,
    PublicationRecord,
    PackageRecord,
    VerificationReport,
    OfficialPackageManifest,
)
FILE_NAMES: dict[str, str] = {
    "RunManifest": "run_manifest_v1.schema.json",
    "RunManifestV2": "run_manifest_v2.schema.json",
    "BatchManifest": "batch_manifest_v1.schema.json",
    "RunAliasIndex": "run_alias_index_v1.schema.json",
    "RangePackageManifest": "range_package_manifest_v1.schema.json",
    "EconomicValidationRecord": "economic_validation_record_v1.schema.json",
    "PerformanceAssessmentRecord": "performance_assessment_record_v1.schema.json",
    "PublicationEligibilityDecision": "publication_eligibility_decision_v1.schema.json",
    "PublicationRecord": "publication_manifest_v1.schema.json",
    "PackageRecord": "package_record_v1.schema.json",
    "VerificationReport": "verification_report_v1.schema.json",
    "OfficialPackageManifest": "official_package_manifest_v1.schema.json",
}
SCHEMA_IDS: dict[str, str] = {
    "RunManifest": "run_manifest@1.0.0",
    "RunManifestV2": "run_manifest@2.0.0",
    "BatchManifest": "batch_manifest@1.0.0",
    "RunAliasIndex": "run_alias_index@1.0.0",
    "RangePackageManifest": "range_package_manifest@1.0.0",
    "EconomicValidationRecord": "economic_validation_record@1.0.0",
    "PerformanceAssessmentRecord": "performance_assessment_record@1.0.0",
    "PublicationEligibilityDecision": "publication_eligibility_decision@1.0.0",
    "PublicationRecord": "publication_manifest@1.0.0",
    "PackageRecord": "package_record@1.0.0",
    "VerificationReport": "verification_report@1.0.0",
    "OfficialPackageManifest": "official_package_manifest@1.0.0",
}


SCHEMA_VERSIONS: dict[str, str] = {
    "RunManifestV2": "2.0.0",
}


def schema_payload(model_type: RunSchemaModel) -> dict[str, Any]:
    """Genera un schema autocontenido con identificador institucional."""

    schema_id = SCHEMA_IDS[model_type.__name__]
    payload = model_type.model_json_schema(mode="validation")
    payload["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    payload["$id"] = f"urn:coordinador:licitacion-2025-02:{schema_id}"
    payload["title"] = schema_id
    payload["x-schema-version"] = SCHEMA_VERSIONS.get(model_type.__name__, "1.0.0")
    return payload


def render_schema(model_type: RunSchemaModel) -> str:
    return json.dumps(schema_payload(model_type), ensure_ascii=False, indent=2) + "\n"


def generate(output_dir: Path, *, check: bool) -> list[str]:
    differences: list[str] = []
    output_dir.mkdir(parents=True, exist_ok=True)
    for model_type in MODELS:
        destination = output_dir / FILE_NAMES[model_type.__name__]
        expected = render_schema(model_type)
        if check:
            if not destination.is_file():
                differences.append(f"FALTA {destination}")
            elif destination.read_text(encoding="utf-8") != expected:
                differences.append(f"DESACTUALIZADO {destination}")
        else:
            destination.write_text(expected, encoding="utf-8", newline="\n")
    return differences


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Genera o verifica JSON Schema de corridas y lifecycle inmutable."
    )
    parser.add_argument("--check", action="store_true", help="Verifica sin escribir.")
    parser.add_argument("--output-dir", default=None, help="Directorio alternativo.")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    root = find_project_root(Path(__file__).resolve().parent)
    output_dir = (
        Path(args.output_dir).resolve()
        if args.output_dir
        else (root / "config" / "schemas" / "runs").resolve()
    )
    differences = generate(output_dir, check=args.check)
    if differences:
        print("\n".join(differences))
        raise SystemExit(1)
    action = "sincronizados" if args.check else "generados"
    print(f"[OK] {len(MODELS)} schemas de corridas {action}: {output_dir}")


if __name__ == "__main__":
    main()
