#!/usr/bin/env python3
"""Subdivide retiros asignados v2 por identidad contractual CNE."""

from __future__ import annotations

import argparse
import json
import multiprocessing
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from licitacion_2025_02.application.contractual_dvc_service import read_portions
from licitacion_2025_02.application.contractual_split_fast_path import (
    FastSplitMetrics,
    compile_portions,
    stream_assigned_contract_rows,
)
from licitacion_2025_02.application.run_context import utc_now_iso
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import (
    AssignedWithdrawalContractV1,
    ContractPortionV1,
)
from licitacion_2025_02.domain.period import parse_period
from licitacion_2025_02.infrastructure.config import load_json
from licitacion_2025_02.infrastructure.contractual_fast_io import (
    write_contractual_rows_atomic,
)
from licitacion_2025_02.infrastructure.hashing import sha256_file
from licitacion_2025_02.infrastructure.logging import configure_logging
from licitacion_2025_02.infrastructure.paths import find_project_root, resolve_path
from licitacion_2025_02.infrastructure.process_memory import effective_worker_count

TOLERANCE_KWH = Decimal("1e-6")


@dataclass(frozen=True, slots=True)
class _SplitTask:
    zone: ZoneId
    aggregate_path: Path
    detail_path: Path
    portions: dict[str, tuple[ContractPortionV1, ...]]
    delimiter: str
    progress_every_rows: int


def _run_split_task(task: _SplitTask) -> tuple[str, dict[str, object], str]:
    metrics = FastSplitMetrics()
    write_metrics = write_contractual_rows_atomic(
        task.detail_path,
        AssignedWithdrawalContractV1,
        stream_assigned_contract_rows(
            aggregate_path=task.aggregate_path,
            portions=task.portions,
            expected_zone=task.zone,
            delimiter=task.delimiter,
            metrics=metrics,
            progress_every_rows=task.progress_every_rows,
        ),
        delimiter=task.delimiter,
    )
    return (
        task.zone.value,
        {
            "aggregate_rows": metrics.rows_input_aggregate,
            "detail_rows": metrics.rows_output_contractual,
            "expansion_factor": (
                metrics.rows_output_contractual / metrics.rows_input_aggregate
                if metrics.rows_input_aggregate
                else 0.0
            ),
            "aggregate_energy_kwh": str(metrics.aggregate_energy_kwh),
            "detail_energy_kwh": str(metrics.contractual_energy_kwh),
            "delta_kwh": str(
                metrics.contractual_energy_kwh - metrics.aggregate_energy_kwh
            ),
            "elapsed_seconds": metrics.elapsed_seconds,
            "rows_per_second": metrics.rows_per_second,
            "write_seconds": write_metrics.elapsed_seconds,
            "write_rows_per_second": write_metrics.rows_per_second,
            "size_bytes": write_metrics.size_bytes,
        },
        str(task.detail_path),
    )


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
    portions = compile_portions(read_portions(portions_path))
    performance = cfg.get("performance") or {}
    requested_workers = int(performance.get("contract_split_workers", 2))
    workers = effective_worker_count(requested_workers, upper_bound=2)
    progress_every_rows = int(performance.get("contract_split_progress_rows", 250_000))

    tasks: list[_SplitTask] = []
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
        tasks.append(
            _SplitTask(
                zone=zone,
                aggregate_path=aggregate_path,
                detail_path=detail_path,
                portions=portions,
                delimiter=";",
                progress_every_rows=progress_every_rows,
            )
        )

    if workers == 1:
        results = [_run_split_task(task) for task in tasks]
    else:
        results = []
        with ProcessPoolExecutor(
            max_workers=workers,
            mp_context=multiprocessing.get_context("spawn"),
        ) as executor:
            futures = {executor.submit(_run_split_task, task): task.zone for task in tasks}
            for future in as_completed(futures):
                zone = futures[future]
                print(f"{zone.value} · separación CNE finalizada", flush=True)
                results.append(future.result())

    outputs: dict[str, str] = {}
    metrics: dict[str, object] = {}
    total_aggregate = Decimal("0")
    total_detail = Decimal("0")
    for zone_name, zone_metrics, detail_output in sorted(results):
        delta = Decimal(str(zone_metrics["delta_kwh"]))
        if abs(delta) > TOLERANCE_KWH:
            raise ValueError(
                f"Retiros CNE no concilian en {zone_name}: delta_kwh={delta}."
            )
        outputs[zone_name] = detail_output
        metrics[zone_name] = zone_metrics
        total_aggregate += Decimal(str(zone_metrics["aggregate_energy_kwh"]))
        total_detail += Decimal(str(zone_metrics["detail_energy_kwh"]))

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
            "contract_split_workers": workers,
            "engine": "positional_contractual_split_parallel_v3",
        },
    }
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Retiros asignados CNE PASS · periodo={yyyymm}")
    print(f"Delta total kWh: {total_detail - total_aggregate}")


if __name__ == "__main__":
    main()
