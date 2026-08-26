#!/usr/bin/env python3
"""Subdivide retiros asignados v2 por identidad contractual CNE."""

from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path

from licitacion_2025_02.application.contractual_dvc_service import (
    portions_by_owner,
    read_portions,
    split_assigned_withdrawals,
)
from licitacion_2025_02.application.run_context import utc_now_iso
from licitacion_2025_02.domain.artifacts import RetiroAsignadoIntervalV2
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import AssignedWithdrawalContractV1
from licitacion_2025_02.domain.period import parse_period
from licitacion_2025_02.infrastructure.artifact_io import iter_artifact_csv
from licitacion_2025_02.infrastructure.config import load_json
from licitacion_2025_02.infrastructure.contractual_artifact_io import (
    write_contractual_csv_atomic,
)
from licitacion_2025_02.infrastructure.hashing import sha256_file
from licitacion_2025_02.infrastructure.logging import configure_logging
from licitacion_2025_02.infrastructure.paths import find_project_root, resolve_path

TOLERANCE_KWH = Decimal("1e-6")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--periodo", required=True)
    parser.add_argument("--config", default=None)
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()
    configure_logging(args.log_level)

    parsed = parse_period(args.periodo)
    yyyymm = parsed.yyyymm
    root = find_project_root(Path(__file__).resolve().parent)
    config_path = (
        Path(args.config).resolve()
        if args.config
        else (root / "config" / "dvc_transform_retiros.json").resolve()
    )
    cfg = load_json(config_path)
    paths = cfg.get("paths") or {}
    output = cfg.get("output") or {}
    processed = resolve_path(root, str(paths.get("processed_dir", "data/processed")))
    base = processed / yyyymm / str(output.get("domain_subdir", "dvc"))
    allocation_dir = base / str(output.get("stage_subdir_asignacion", "asignacion"))
    assigned_dir = base / str(
        output.get("stage_subdir_retiros_asignados_15min", "retiros_asignados_15min")
    )
    portions_path = allocation_dir / str(
        output.get(
            "contract_portions_filename_template",
            "porciones_contractuales_cne__{yyyymm}.csv",
        )
    ).format(yyyymm=yyyymm)
    portions = read_portions(portions_path)
    owner_portions = portions_by_owner(portions)

    outputs: dict[str, str] = {}
    metrics: dict[str, object] = {}
    total_aggregate = Decimal("0")
    total_detail = Decimal("0")

    for zone in (ZoneId.Z2, ZoneId.Z3):
        key = zone.value.lower()
        aggregate_path = assigned_dir / str(
            output.get(
                f"{key}_15min_filename_template",
                f"retiros_asignados_15min__{key}__{{yyyymm}}.csv",
            )
        ).format(yyyymm=yyyymm)
        detail_path = assigned_dir / str(
            output.get(
                f"{key}_contract_15min_filename_template",
                f"retiros_asignados_cne_15min__{key}__{{yyyymm}}.csv",
            )
        ).format(yyyymm=yyyymm)

        aggregate_sum = Decimal("0")
        detail_sum = Decimal("0")
        input_rows = 0
        detail_rows = 0

        def detail_records():
            nonlocal aggregate_sum, detail_sum, input_rows, detail_rows
            for aggregate in iter_artifact_csv(
                aggregate_path, RetiroAsignadoIntervalV2
            ):
                input_rows += 1
                aggregate_sum += aggregate.energia_asignada_kwh
                parts = owner_portions.get(aggregate.nombre_corto.upper())
                if not parts:
                    raise ValueError(
                        f"Sin porciones contractuales para {aggregate.nombre_corto}."
                    )
                split = split_assigned_withdrawals((aggregate,), parts)
                for record in split:
                    detail_rows += 1
                    detail_sum += record.energia_asignada_contractual_kwh
                    yield record

        write_metrics = write_contractual_csv_atomic(
            detail_path,
            AssignedWithdrawalContractV1,
            detail_records(),
        )
        delta = detail_sum - aggregate_sum
        if abs(delta) > TOLERANCE_KWH:
            raise ValueError(
                f"Retiros CNE no concilian en {zone.value}: delta_kwh={delta}."
            )
        outputs[zone.value] = str(detail_path)
        metrics[zone.value] = {
            "aggregate_rows": input_rows,
            "detail_rows": detail_rows,
            "expansion_factor": (detail_rows / input_rows if input_rows else 0.0),
            "aggregate_energy_kwh": str(aggregate_sum),
            "detail_energy_kwh": str(detail_sum),
            "delta_kwh": str(delta),
            "write_seconds": write_metrics.elapsed_seconds,
            "write_rows_per_second": write_metrics.rows_per_second,
            "size_bytes": write_metrics.size_bytes,
        }
        total_aggregate += aggregate_sum
        total_detail += detail_sum

    manifest_path = assigned_dir / str(
        output.get(
            "assigned_contract_manifest_filename_template",
            "retiros_asignados_cne_15min__{yyyymm}__manifest.json",
        )
    ).format(yyyymm=yyyymm)
    manifest = {
        "schema_version": "1.0.0",
        "created_at_utc": utc_now_iso(),
        "periodo": yyyymm,
        "contract_id": "licitacion_2025_02",
        "source": {
            "contract_portions": str(portions_path),
            "contract_portions_sha256": sha256_file(portions_path),
        },
        "outputs": outputs,
        "metrics": {
            **metrics,
            "aggregate_energy_kwh_total": str(total_aggregate),
            "detail_energy_kwh_total": str(total_detail),
            "delta_kwh_total": str(total_detail - total_aggregate),
        },
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Retiros asignados CNE PASS · periodo={yyyymm}")
    print(f"Delta total kWh: {total_detail - total_aggregate}")


if __name__ == "__main__":
    main()
