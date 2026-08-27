"""Captura y verifica el perfil estructural CNE de Asignación DX 2026S1."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from licitacion_2025_02.application.contract_allocation_service import (
    ContractualProfileResult,
    build_contractual_profile,
    load_contractual_dimension_catalog,
    validate_contractual_catalog,
    write_profile_evidence,
)
from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.domain.period import Period, parse_period
from licitacion_2025_02.infrastructure.config import load_json_object
from licitacion_2025_02.infrastructure.paths import find_project_root, resolve_path

type Command = Literal["capture", "check", "profile"]
DEFAULT_PERIODS = ("202601", "202602", "202603", "202604", "202605", "202606")
DEFAULT_GOLDEN = Path("tests/golden/2026S1/contractual_profile_v1.json")
DEFAULT_EVIDENCE = Path("_ci/phase02-contractual-profile")


def _mapping(value: object) -> dict[str, Any]:
    return dict(value) if isinstance(value, dict) else {}


def _payload_text(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def _write_atomic(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.", suffix=".tmp", dir=path.parent, text=True
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _resolve_inputs(
    root: Path,
    periods: Sequence[Period],
) -> tuple[Path, Path, dict[str, Path], str, str, str, str]:
    project = load_project_configuration(root)
    config_path = resolve_path(root, project.contract.workflow.dvc_transform_withdrawals)
    config = load_json_object(config_path)
    paths = _mapping(config.get("paths"))
    source = _mapping(config.get("input"))

    master_root = resolve_path(root, str(paths.get("inputs_master_dir", "inputs/master")))
    monthly_root = resolve_path(root, str(paths.get("inputs_monthly_dir", "inputs/monthly")))
    master_subdir = str(source.get("owners_master_subdir", "dvc"))
    catalog_path = (
        master_root
        / master_subdir
        / str(
            source.get(
                "contractual_dimensions_filename",
                "dimensiones_contractuales_licitacion_2025_02.csv",
            )
        )
    ).resolve()
    owners_path = (
        master_root
        / master_subdir
        / str(
            source.get(
                "owners_master_filename",
                "propietarios_objetivo_licitacion_2025_02.csv",
            )
        )
    ).resolve()
    assignment_subdir = Path(str(source.get("asignacion_dx_monthly_subdir", "dvc/asignacion_dx")))
    assignment_template = str(
        source.get("asignacion_dx_filename_template", "Asignacion DX {yymm}Def.csv")
    )
    assignment_paths = {
        period.yyyymm: (
            monthly_root
            / period.yyyymm
            / assignment_subdir
            / assignment_template.format(yyyymm=period.yyyymm, yymm=period.yymm)
        ).resolve()
        for period in periods
    }
    return (
        catalog_path,
        owners_path,
        assignment_paths,
        str(source.get("suministrador_objetivo", project.contract.supplier_id)),
        str(source.get("codigo_cne_prefix", "2025/02")),
        str(source.get("delimiter", ";")),
        str(source.get("encoding", "utf-8")),
    )


def build_current_profile(root: Path, period_values: Sequence[str]) -> ContractualProfileResult:
    """Construye el perfil actual usando las rutas productivas declaradas."""

    periods = tuple(parse_period(value) for value in period_values)
    project = load_project_configuration(root)
    (
        catalog_path,
        owners_path,
        assignment_paths,
        supplier,
        code_prefix,
        delimiter,
        encoding,
    ) = _resolve_inputs(root, periods)
    catalog = load_contractual_dimension_catalog(
        catalog_path,
        contract_id=project.contract.contract_id,
        delimiter=delimiter,
        encoding=encoding,
    )
    validate_contractual_catalog(
        catalog,
        tender=project.tender,
        contract=project.contract,
        legacy_owners_path=owners_path,
    )
    return build_contractual_profile(
        repo_root=root,
        catalog=catalog,
        periods=periods,
        assignment_paths=assignment_paths,
        target_supplier_id=supplier,
        contract_code_prefix=code_prefix,
        catalog_path=catalog_path,
        legacy_owners_path=owners_path,
        delimiter=delimiter,
        encoding=encoding,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("capture", "check", "profile"))
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--period", action="append", dest="periods")
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--evidence-dir", type=Path, default=DEFAULT_EVIDENCE)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    root = find_project_root((args.root or Path.cwd()).resolve())
    period_values = tuple(args.periods or DEFAULT_PERIODS)
    result = build_current_profile(root, period_values)
    payload = result.payload
    evidence_dir = resolve_path(root, str(args.evidence_dir))
    profile_path, combinations_path, coverage_path = write_profile_evidence(
        result,
        destination=evidence_dir,
    )

    print(f"Perfil contractual {payload['status']}")
    print(
        "Dimensiones: "
        f"{payload['catalog']['entries']} "
        f"(DIRECTO={payload['catalog']['direct_entries']}, "
        f"ASIGNACION_DX={payload['catalog']['dx_entries']})"
    )
    print(f"Períodos: {len(payload['periods'])}")
    print(f"Códigos CNE exactos: {payload['cross_period']['contract_codes_exact']}")
    print(f"Combinaciones contractuales: {payload['cross_period']['contract_combinations']}")
    print(f"Evidencia JSON: {profile_path}")
    print(f"Combinaciones CSV: {combinations_path}")
    print(f"Cobertura CSV: {coverage_path}")

    if payload["status"] != "PASS":
        print("Bloqueos:")
        for issue in payload["blocking_issues"]:
            print(f"- {issue}")
        return 2

    golden_path = resolve_path(root, str(args.golden))
    expected = _payload_text(payload)
    command: Command = args.command
    if command == "profile":
        return 0
    if command == "capture":
        if golden_path.exists():
            print(f"El golden ya existe; use check o elimínelo de forma explícita: {golden_path}")
            return 3
        _write_atomic(golden_path, expected)
        print(f"Golden generado: {golden_path}")
        return 0

    if not golden_path.is_file():
        print(f"No existe golden contractual: {golden_path}")
        return 4
    observed = golden_path.read_text(encoding="utf-8")
    if observed != expected:
        print(f"FAIL perfil contractual con deriva: {golden_path}")
        return 5
    print(f"PASS perfil contractual sin deriva: {golden_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
