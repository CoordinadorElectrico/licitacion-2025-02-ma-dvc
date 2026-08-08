"""Puerta de cobertura global y del dominio contractual a partir de coverage.py JSON."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class CoverageMeasure:
    """Medición branch-aware de un conjunto de archivos."""

    covered: int
    total: int

    @property
    def percent(self) -> float:
        """Porcentaje cubierto, incluyendo statements y branches."""

        return 100.0 if self.total == 0 else self.covered / self.total * 100.0


@dataclass(frozen=True, slots=True)
class CoverageGateResult:
    """Resultado auditable de ambas puertas de cobertura."""

    status: str
    global_coverage: CoverageMeasure
    domain_coverage: CoverageMeasure
    global_minimum: float
    domain_minimum: float

    def as_dict(self) -> dict[str, object]:
        """Representación JSON estable del resultado."""

        return {
            "status": self.status,
            "global": {
                **asdict(self.global_coverage),
                "percent": round(self.global_coverage.percent, 4),
                "minimum": self.global_minimum,
            },
            "domain": {
                **asdict(self.domain_coverage),
                "percent": round(self.domain_coverage.percent, 4),
                "minimum": self.domain_minimum,
            },
        }


def _measure(
    files: Mapping[str, Any],
    *,
    include: Callable[[str], bool],
) -> CoverageMeasure:
    covered = 0
    total = 0
    for raw_path, payload in files.items():
        normalized = raw_path.replace("\\", "/")
        if not include(normalized):
            continue
        summary = payload["summary"]
        covered += int(summary["covered_lines"]) + int(summary["covered_branches"])
        total += int(summary["num_statements"]) + int(summary["num_branches"])
    return CoverageMeasure(covered=covered, total=total)


def evaluate_coverage(
    coverage_payload: Mapping[str, Any],
    *,
    global_minimum: float,
    domain_minimum: float,
) -> CoverageGateResult:
    """Evalúa cobertura global y cobertura del paquete ``domain``."""

    files = coverage_payload.get("files")
    if not isinstance(files, Mapping) or not files:
        raise ValueError("El informe coverage JSON no contiene un mapping 'files' utilizable.")

    global_coverage = _measure(files, include=lambda _path: True)
    domain_coverage = _measure(
        files,
        include=lambda path: "/licitacion_2025_02/domain/" in f"/{path}",
    )
    if domain_coverage.total == 0:
        raise ValueError("El informe no contiene archivos del paquete contractual 'domain'.")

    passed = (
        global_coverage.percent + 1e-12 >= global_minimum
        and domain_coverage.percent + 1e-12 >= domain_minimum
    )
    return CoverageGateResult(
        status="PASS" if passed else "FAIL",
        global_coverage=global_coverage,
        domain_coverage=domain_coverage,
        global_minimum=global_minimum,
        domain_minimum=domain_minimum,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coverage-json", type=Path, required=True)
    parser.add_argument("--global-min", type=float, default=80.0)
    parser.add_argument("--domain-min", type=float, default=90.0)
    parser.add_argument("--output-json", type=Path, default=None)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if not 0 <= args.global_min <= 100:
        raise SystemExit("--global-min debe estar entre 0 y 100.")
    if not 0 <= args.domain_min <= 100:
        raise SystemExit("--domain-min debe estar entre 0 y 100.")

    payload = json.loads(args.coverage_json.read_text(encoding="utf-8"))
    result = evaluate_coverage(
        payload,
        global_minimum=args.global_min,
        domain_minimum=args.domain_min,
    )
    output = json.dumps(result.as_dict(), ensure_ascii=False, indent=2) + "\n"
    print(output, end="")

    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(output, encoding="utf-8", newline="\n")

    if result.status != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
