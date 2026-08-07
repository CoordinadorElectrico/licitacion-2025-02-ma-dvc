"""Benchmark reproducible del ruteo compilado hacia puntos de compra."""

from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path
from time import perf_counter

from licitacion_2025_02.application.project_configuration import (
    load_project_configuration,
)
from licitacion_2025_02.application.purchase_point_routing import (
    compile_purchase_route,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=2_928_960)
    parser.add_argument("--minimum-rows-per-second", type=float, default=500_000)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.rows <= 0:
        raise SystemExit("--rows debe ser mayor que cero")
    if args.minimum_rows_per_second < 0:
        raise SystemExit("--minimum-rows-per-second no puede ser negativo")

    project = load_project_configuration(Path.cwd())
    route = compile_purchase_route(
        reference_factors=(
            ("ALTO JAHUEL 220", "0.40"),
            ("ANCOA 220", "0.35"),
            ("CHENA 220", "0.25"),
        ),
        loss_factor="1.02",
        allowed_purchase_points=None,
        dvc_config=project.contract.dvc,
    )
    source_energy = -41.107816
    accumulator = [0.0] * len(route.points)
    started = perf_counter()
    for _ in range(args.rows):
        for index, point in enumerate(route.points):
            accumulator[index] += source_energy * point.total_multiplier_float
    elapsed = max(perf_counter() - started, 1e-9)
    rate = args.rows / elapsed
    passed = rate >= args.minimum_rows_per_second
    observed = sum(Decimal(str(value)) for value in accumulator)
    payload = {
        "engine": "compiled_linear_routes_v1",
        "rows": args.rows,
        "purchase_points_per_row": len(route.points),
        "processing_seconds": elapsed,
        "rows_per_second": rate,
        "minimum_rows_per_second": args.minimum_rows_per_second,
        "performance_status": "PASS" if passed else "FAIL",
        "aggregate_checksum": str(observed),
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print("Benchmark ruteo punto de compra · compiled_linear_routes_v1")
        for key, value in payload.items():
            print(f"{key}: {value}")
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
