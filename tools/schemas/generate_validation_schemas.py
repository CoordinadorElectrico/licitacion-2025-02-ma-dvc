#!/usr/bin/env python3
"""Genera y verifica JSON Schema del informe formal de validación."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from licitacion_2025_02.domain.validation import ValidationReport
from licitacion_2025_02.infrastructure.paths import find_project_root


def render_schema() -> str:
    payload = ValidationReport.model_json_schema(mode="validation")
    payload["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    payload["$id"] = "urn:coordinador:licitacion-2025-02:validation_report@1.0.0"
    payload["title"] = "validation_report@1.0.0"
    payload["x-schema-version"] = "1.0.0"
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def generate(output_dir: Path, *, check: bool) -> list[str]:
    destination = output_dir / "validation_report_v1.schema.json"
    expected = render_schema()
    if check:
        if not destination.is_file():
            return [f"FALTA {destination}"]
        if destination.read_text(encoding="utf-8") != expected:
            return [f"DESACTUALIZADO {destination}"]
        return []
    output_dir.mkdir(parents=True, exist_ok=True)
    destination.write_text(expected, encoding="utf-8", newline="\n")
    return []


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--output-dir", default=None)
    args = parser.parse_args()
    root = find_project_root(Path(__file__).resolve().parent)
    output_dir = (
        Path(args.output_dir).resolve()
        if args.output_dir
        else root / "config" / "schemas" / "validation"
    )
    differences = generate(output_dir, check=args.check)
    if differences:
        print("\n".join(differences))
        raise SystemExit(1)
    action = "sincronizado" if args.check else "generado"
    print(f"[OK] 1 schema de validation_report {action}: {output_dir}")


if __name__ == "__main__":
    main()
