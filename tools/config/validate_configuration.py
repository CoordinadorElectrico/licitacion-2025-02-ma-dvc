"""Valida la configuración del proyecto sin depender del CLI instalado."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from licitacion_2025_02.application.configuration_validation import (
    validate_project_configuration,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Valida contrato, calendario, CPI, modulación, vigencias y hashes."
    )
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--contract", type=Path, default=None)
    parser.add_argument("--json", action="store_true", dest="json_output")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    report = validate_project_configuration(args.root, contract_path=args.contract)
    if args.json_output:
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(f"Configuración {report.status}: {report.contract_id}")
        for check in report.checks:
            print(f"[{check.status}] {check.check_id}: {check.message}")
    return 0 if report.passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
