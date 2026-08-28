#!/usr/bin/env python3
"""Genera participaciones mensuales por código CNE y suministrador."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from licitacion_2025_02.application.contractual_dvc_service import (
    ContractCodeReviewRequired,
    build_contract_portions_with_audit,
    write_models,
)
from licitacion_2025_02.application.run_context import utc_now_iso
from licitacion_2025_02.infrastructure.config import load_json
from licitacion_2025_02.infrastructure.contractual_dimensions import (
    load_contractual_dimension_catalog,
)
from licitacion_2025_02.infrastructure.hashing import sha256_file
from licitacion_2025_02.infrastructure.logging import configure_logging
from licitacion_2025_02.infrastructure.paths import find_project_root, resolve_path
from licitacion_2025_02.domain.contractual_artifacts import ContractPortionV1
from licitacion_2025_02.domain.period import parse_period


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--periodo", required=True)
    parser.add_argument("--config", default=None)
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()
    configure_logging(args.log_level)

    period = parse_period(args.periodo)
    yyyymm = period.yyyymm
    yymm = period.yymm
    root = find_project_root(Path(__file__).resolve().parent)
    config_path = (
        Path(args.config).resolve()
        if args.config
        else (root / "config" / "dvc_transform_retiros.json").resolve()
    )
    cfg = load_json(config_path)
    paths = cfg.get("paths") or {}
    input_cfg = cfg.get("input") or {}
    output_cfg = cfg.get("output") or {}

    processed = resolve_path(root, str(paths.get("processed_dir", "data/processed")))
    master_dir = resolve_path(root, str(paths.get("inputs_master_dir", "inputs/master")))
    monthly_dir = resolve_path(root, str(paths.get("inputs_monthly_dir", "inputs/monthly")))
    dimensions_path = (
        master_dir
        / str(input_cfg.get("owners_master_subdir", "dvc"))
        / str(
            input_cfg.get(
                "contractual_dimensions_filename",
                "dimensiones_contractuales_licitacion_2025_02.csv",
            )
        )
    ).resolve()
    assignment_path = (
        monthly_dir
        / yyyymm
        / Path(str(input_cfg.get("asignacion_dx_monthly_subdir", "dvc/asignacion_dx")))
        / str(input_cfg.get("asignacion_dx_filename_template", "Asignacion DX {yymm}Def.csv")).format(
            yymm=yymm
        )
    ).resolve()
    out_dir = (
        processed
        / yyyymm
        / str(output_cfg.get("domain_subdir", "dvc"))
        / str(output_cfg.get("stage_subdir_asignacion", "asignacion"))
    ).resolve()
    factors = out_dir / str(
        output_cfg.get("factors_filename_template", "factores_asignacion_dx__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    portions_path = out_dir / str(
        output_cfg.get(
            "contract_portions_filename_template",
            "porciones_contractuales_cne__{yyyymm}.csv",
        )
    ).format(yyyymm=yyyymm)
    manifest_path = out_dir / str(
        output_cfg.get(
            "contract_portions_manifest_filename_template",
            "porciones_contractuales_cne__{yyyymm}__manifest.json",
        )
    ).format(yyyymm=yyyymm)

    catalog = load_contractual_dimension_catalog(dimensions_path, contract_id="licitacion_2025_02")
    common_manifest = {
        "schema_version": "1.1.0",
        "created_at_utc": utc_now_iso(),
        "periodo": yyyymm,
        "contract_id": "licitacion_2025_02",
        "inputs": {
            "contractual_dimensions": str(dimensions_path),
            "assignment_dx": str(assignment_path),
            "allocation_factors": str(factors),
        },
        "hashes": {
            "contractual_dimensions": sha256_file(dimensions_path),
            "assignment_dx": sha256_file(assignment_path),
            "allocation_factors": sha256_file(factors),
        },
    }
    try:
        result = build_contract_portions_with_audit(
            period=yyyymm,
            catalog=catalog,
            assignment_dx_path=assignment_path,
            factors_path=factors,
            target_supplier_id=str(input_cfg.get("suministrador_objetivo", "ENEL_GENERACION")),
            contract_code_prefix=str(input_cfg.get("codigo_cne_prefix", "2025/02")),
            delimiter=str(input_cfg.get("delimiter", ";")),
            encoding=str(input_cfg.get("encoding", "utf-8")),
        )
    except ContractCodeReviewRequired as exc:
        failure_manifest = {
            **common_manifest,
            "status": "FAIL",
            "outputs": {},
            "normalization": exc.audit,
            "metrics": {"rows": 0, "owners": 0, "codes": 0},
        }
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(failure_manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        raise

    portions = result.portions
    row_count = write_models(portions_path, ContractPortionV1, portions)
    manifest = {
        **common_manifest,
        "status": "PASS",
        "outputs": {"contract_portions": str(portions_path)},
        "hashes": {
            **common_manifest["hashes"],
            "contract_portions": sha256_file(portions_path),
        },
        "normalization": result.normalization,
        "metrics": {
            "rows": row_count,
            "owners": len({item.nombre_corto for item in portions}),
            "codes": len({item.codigo_contrato_cne for item in portions}),
        },
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Porciones contractuales PASS · filas={row_count}")
    print(portions_path)


if __name__ == "__main__":
    main()
