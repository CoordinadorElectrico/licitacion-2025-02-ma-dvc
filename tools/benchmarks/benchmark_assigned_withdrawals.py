"""Benchmark reproducible del motor streaming de retiros asignados."""

from __future__ import annotations

import argparse
import csv
import json
import tempfile
from pathlib import Path
from time import perf_counter

from licitacion_2025_02.application.assigned_withdrawal_stream import (
    SerializedInterval,
    compile_interval_index,
    compile_owner_plans,
    stream_assigned_withdrawals,
)
from licitacion_2025_02.domain.artifacts import RetiroAsignadoIntervalV2

DIAGNOSTIC_FIELDS = (
    "motivo",
    "nombre_barra",
    "tension",
    "clave",
    "Cuarto de Hora",
    "Fecha_Medicion",
    "fecha",
    "hora",
    "cuarto_hora",
    "timestamp_intervalo",
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "intervalo_operacional",
    "timestamp_referencia",
    "timestamp_referencia_ambigua",
    "descripcion",
    "medida_3",
    "Zona",
    "Nombre_Corto",
    "detalle",
)


def build_interval_index() -> tuple[SerializedInterval | None, ...]:
    metadata: dict[int, dict[str, object]] = {}
    for quarter_month in range(1, 2_881):
        operational_month_hour = (quarter_month - 1) // 4 + 1
        quarter = (quarter_month - 1) % 4 + 1
        day = (operational_month_hour - 1) // 24 + 1
        operational_hour = (operational_month_hour - 1) % 24 + 1
        metadata[quarter_month] = {
            "fecha_operacional": f"2026-06-{day:02d}",
            "hora_operacional": operational_hour,
            "cuarto_hora": quarter,
            "hora_mes_operacional": operational_month_hour,
            "intervalo_operacional": (f"202606{day:02d}_{operational_hour:02d}_{quarter}"),
            "timestamp_referencia": (
                f"2026-06-{day:02d}T{operational_hour - 1:02d}:{(quarter - 1) * 15:02d}"
            ),
            "timestamp_referencia_ambigua": False,
        }
    return compile_interval_index(metadata, period="202606")


def generate_input(path: Path, *, rows: int) -> None:
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, delimiter=";", lineterminator="\n")
        writer.writerow(
            [
                "nombre_barra",
                "tension",
                "clave",
                "Cuarto de Hora",
                "Fecha_Medicion",
                "descripcion",
                "medida_3",
                "Zona",
                "Nombre_Corto",
            ]
        )
        batch: list[list[object]] = []
        for index in range(rows):
            quarter_month = index % 2_880 + 1
            batch.append(
                [
                    "ALCONES",
                    "23",
                    f"KEY_{index // 2_880:04d}",
                    quarter_month,
                    "2026-06-01 00:00:00",
                    "BENCHMARK",
                    "-41.107816",
                    "Norte Distribución",
                    "OWNER",
                ]
            )
            if len(batch) >= 20_000:
                writer.writerows(batch)
                batch.clear()
        if batch:
            writer.writerows(batch)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Mide la ruta intensiva de retiros asignados sin usar datos operacionales reales."
        )
    )
    parser.add_argument("--rows", type=int, default=500_000)
    parser.add_argument("--projected-rows", type=int, default=2_928_960)
    parser.add_argument("--minimum-rows-per-second", type=float, default=10_000.0)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--output-json", type=Path, default=None)
    args = parser.parse_args()

    if args.rows <= 0:
        raise SystemExit("--rows debe ser mayor que cero")
    if args.projected_rows <= 0:
        raise SystemExit("--projected-rows debe ser mayor que cero")
    if args.minimum_rows_per_second < 0:
        raise SystemExit("--minimum-rows-per-second no puede ser negativo")

    with tempfile.TemporaryDirectory(prefix="ma_dvc_benchmark_") as directory:
        root = Path(directory)
        input_path = root / "input.csv"
        z2_path = root / "z2.csv.tmp"
        z3_path = root / "z3.csv.tmp"

        generate_started = perf_counter()
        generate_input(input_path, rows=args.rows)
        generate_elapsed = perf_counter() - generate_started

        plans = compile_owner_plans(
            {"OWNER": {"zona_licitacion": "Z2", "metodo_asignacion": "DX"}},
            {"OWNER": 0.25},
            factor_tolerance="1e-9",
        )
        result = stream_assigned_withdrawals(
            input_path=input_path,
            output_z2_tmp=z2_path,
            output_z3_tmp=z3_path,
            diagnostic_tmp=None,
            output_fields=RetiroAsignadoIntervalV2.csv_fields(),
            diagnostic_fields=DIAGNOSTIC_FIELDS,
            owner_plans=plans,
            interval_index=build_interval_index(),
            delimiter=";",
            encoding="utf-8",
            expected_rows=args.rows,
            progress_every_rows=0,
        )

        projected_seconds = args.projected_rows / result.rows_per_second
        passed = result.rows_per_second >= args.minimum_rows_per_second
        payload = {
            "engine": "streaming_positional_v2",
            "rows": args.rows,
            "input_generation_seconds": generate_elapsed,
            "processing_seconds": result.elapsed_seconds,
            "rows_per_second": result.rows_per_second,
            "minimum_rows_per_second": args.minimum_rows_per_second,
            "performance_status": "PASS" if passed else "FAIL",
            "projected_rows": args.projected_rows,
            "projected_processing_seconds": projected_seconds,
            "projected_processing_minutes": projected_seconds / 60,
            "input_mb": input_path.stat().st_size / 1_000_000,
            "output_mb": z2_path.stat().st_size / 1_000_000,
            "diagnostic_rows": result.diagnostic_rows,
            "validated_sample_rows": result.validated_sample_rows,
        }

        if args.output_json is not None:
            args.output_json.parent.mkdir(parents=True, exist_ok=True)
            args.output_json.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )

        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print("Benchmark retiros asignados · streaming_positional_v2")
            for key, value in payload.items():
                print(f"{key}: {value}")

        if not passed:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
