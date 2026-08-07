"""Benchmark reproducible de la valorización DVC intensiva."""

from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path
from time import perf_counter

from licitacion_2025_02.application.dvc_fast_path import (
    aggregate_dvc_hour_rows_fast,
    build_dvc_interval_rows_fast,
    compile_modulations,
)
from licitacion_2025_02.domain.contract import DvcConfig


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Benchmark de la ruta DVC rápida.")
    parser.add_argument("--rows", type=int, default=132_480)
    parser.add_argument("--minimum-rows-per-second", type=float, default=25_000.0)
    parser.add_argument("--output-json", type=Path, default=None)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.rows <= 0:
        raise ValueError("--rows debe ser mayor que cero.")

    dvc_config = DvcConfig(
        kwh_per_mwh=Decimal("1000"),
        withdrawal_sign_multiplier=Decimal("-1"),
        reference_sum_tolerance=Decimal("1e-6"),
        factor_tolerance=Decimal("1e-9"),
        zero_energy_tolerance_mwh=Decimal("1e-12"),
    )
    compiled = compile_modulations(
        modulation_by_normalized_bar={"ALTO JAHUEL 220": 1.0811},
        display_by_normalized_bar={"ALTO JAHUEL 220": "ALTO JAHUEL 220"},
        offer_factor=1.0811,
        dvc_config=dvc_config,
    )
    intervals = 2_880
    energy_rows = []
    mai: dict[str, float] = {}
    for index in range(args.rows):
        qh_month = index % intervals + 1
        day_index = (qh_month - 1) // 96 + 1
        qh_day = (qh_month - 1) % 96
        hour = qh_day // 4 + 1
        quarter = qh_day % 4 + 1
        interval = f"202606{day_index:02d}_{hour:02d}_{quarter}"
        mai[interval] = -20.0
        energy_rows.append(
            {
                "fecha_operacional": f"2026-06-{day_index:02d}",
                "hora_operacional": hour,
                "cuarto_hora": quarter,
                "hora_mes_operacional": (qh_month - 1) // 4 + 1,
                "intervalo_operacional": interval,
                "timestamp_referencia": "",
                "timestamp_referencia_ambigua": False,
                "barra_pto_compra": "ALTO JAHUEL 220",
                "energia_pto_compra_kwh": -1000.0,
                "source_rows_count": 1,
            }
        )

    started = perf_counter()
    interval_rows = build_dvc_interval_rows_fast(
        period="202606",
        zone="Z2",
        energy_rows=energy_rows,
        mai_by_interval=mai,
        compiled_modulations=compiled,
        methodology="15min_valoriza_luego_agrega",
    )
    interval_seconds = max(perf_counter() - started, 1e-9)
    interval_rate = len(interval_rows) / interval_seconds

    started_hourly = perf_counter()
    hourly_rows, _, _ = aggregate_dvc_hour_rows_fast(
        period="202606",
        dvc_rows=interval_rows,
        dvc_config=dvc_config,
        methodology="15min_valoriza_luego_agrega",
    )
    hourly_seconds = max(perf_counter() - started_hourly, 1e-9)

    payload = {
        "rows": len(interval_rows),
        "hours": len(hourly_rows),
        "interval_seconds": interval_seconds,
        "interval_rows_per_second": interval_rate,
        "hourly_seconds": hourly_seconds,
        "minimum_rows_per_second": args.minimum_rows_per_second,
        "performance_status": ("PASS" if interval_rate >= args.minimum_rows_per_second else "FAIL"),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    if payload["performance_status"] != "PASS":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
