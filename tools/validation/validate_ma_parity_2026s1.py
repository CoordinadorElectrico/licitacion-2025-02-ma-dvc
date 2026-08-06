#!/usr/bin/env python3
"""Valida paridad del motor Python contra las salidas aprobadas de 2026S1."""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path

from licitacion_2025_02.application.project_configuration import (
    load_project_configuration,
)
from licitacion_2025_02.domain.ma import calculate_ma
from licitacion_2025_02.domain.period import Period
from licitacion_2025_02.domain.pricing import calculate_indexed_energy_price
from licitacion_2025_02.domain.units import as_decimal
from licitacion_2025_02.infrastructure.csv_io import (
    get_first,
    read_csv_dicts,
)
from licitacion_2025_02.infrastructure.paths import find_project_root

PERIODS_2026S1 = tuple(Period(2026, month) for month in range(1, 7))


@dataclass(frozen=True, slots=True)
class ZoneParity:
    """Resultado de paridad de una zona y período."""

    period: str
    zone: str
    rows: int
    pci_mismatches: int
    mai_mismatches: int
    price_mismatches: int
    max_abs_pci_delta: str
    max_abs_mai_delta: str
    max_abs_price_delta: str

    @property
    def passed(self) -> bool:
        return self.pci_mismatches == 0 and self.mai_mismatches == 0 and self.price_mismatches == 0


def _mai_path(root: Path, period: Period, zone: str) -> Path:
    return (
        root
        / "data"
        / "processed"
        / period.yyyymm
        / "ma"
        / "mai_15min"
        / f"mai_15min__{zone}__{period.yyyymm}.csv"
    )


def validate_zone(
    *,
    root: Path,
    period: Period,
    zone: str,
    tolerance: Decimal,
) -> ZoneParity:
    project = load_project_configuration(root)
    price_result = calculate_indexed_energy_price(
        project.contract,
        project.cpi_observations(),
        period,
    )
    rows = read_csv_dicts(_mai_path(root, period, zone))

    pci_mismatches = 0
    mai_mismatches = 0
    price_mismatches = 0
    max_pci = Decimal("0")
    max_mai = Decimal("0")
    max_price = Decimal("0")

    for row in rows:
        cmg = as_decimal(
            get_first(row, ("cmg_usd_mwh",)),
            field_name="cmg_usd_mwh",
        )
        expected = calculate_ma(
            cmg,
            price_result.price_energy_usd_mwh,
            project.contract.thresholds,
        )
        observed_mai = as_decimal(
            get_first(row, ("mai_usd_mwh",)),
            field_name="mai_usd_mwh",
        )
        observed_pci = as_decimal(
            get_first(
                row,
                ("pci_usd_mwh", "precio_contrato_usd_mwh"),
            ),
            field_name="pci_usd_mwh",
        )
        price_raw = get_first(
            row,
            ("precio_energia_indexado_usd_mwh",),
            default="",
        )
        observed_price = (
            as_decimal(
                price_raw,
                field_name="precio_energia_indexado_usd_mwh",
            )
            if str(price_raw).strip()
            else observed_pci - observed_mai
        )

        pci_delta = abs(observed_pci - expected.pci_usd_mwh)
        mai_delta = abs(observed_mai - expected.mai_usd_mwh)
        price_delta = abs(observed_price - price_result.price_energy_usd_mwh)
        max_pci = max(max_pci, pci_delta)
        max_mai = max(max_mai, mai_delta)
        max_price = max(max_price, price_delta)
        pci_mismatches += pci_delta > tolerance
        mai_mismatches += mai_delta > tolerance
        price_mismatches += price_delta > tolerance

    return ZoneParity(
        period=period.yyyymm,
        zone=zone,
        rows=len(rows),
        pci_mismatches=pci_mismatches,
        mai_mismatches=mai_mismatches,
        price_mismatches=price_mismatches,
        max_abs_pci_delta=str(max_pci),
        max_abs_mai_delta=str(max_mai),
        max_abs_price_delta=str(max_price),
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Compara el motor Python con los MAi aprobados de enero a junio "
            "de 2026 sin modificar resultados."
        )
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Raíz del repositorio.",
    )
    parser.add_argument(
        "--tolerance",
        default="1e-9",
        help="Tolerancia absoluta decimal.",
    )
    parser.add_argument(
        "--output-dir",
        default="_runs",
        help="Directorio local de resultados.",
    )
    return parser


def main() -> int:
    args = build_arg_parser().parse_args()
    root = Path(args.root).resolve() if args.root else find_project_root(Path.cwd())
    tolerance = Decimal(str(args.tolerance))
    output_dir = (root / args.output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    results = [
        validate_zone(
            root=root,
            period=period,
            zone=zone,
            tolerance=tolerance,
        )
        for period in PERIODS_2026S1
        for zone in ("z2", "z3")
    ]
    passed = all(result.passed for result in results)

    output_json = output_dir / "paridad_ma_python_2026s1.json"
    output_csv = output_dir / "paridad_ma_python_2026s1.csv"
    output_json.write_text(
        json.dumps(
            {
                "status": "PASS" if passed else "FAIL",
                "tolerance": str(tolerance),
                "results": [
                    {
                        **asdict(result),
                        "status": ("PASS" if result.passed else "FAIL"),
                    }
                    for result in results
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    with output_csv.open(
        "w",
        encoding="utf-8-sig",
        newline="",
    ) as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "period",
                "zone",
                "rows",
                "pci_mismatches",
                "mai_mismatches",
                "price_mismatches",
                "max_abs_pci_delta",
                "max_abs_mai_delta",
                "max_abs_price_delta",
                "status",
            ],
            delimiter=";",
        )
        writer.writeheader()

        for result in results:
            writer.writerow(
                {
                    **asdict(result),
                    "status": "PASS" if result.passed else "FAIL",
                }
            )

    for result in results:
        print(
            result.period,
            result.zone.upper(),
            "PASS" if result.passed else "FAIL",
            f"filas={result.rows}",
            f"max_delta_mai={result.max_abs_mai_delta}",
        )

    print(f"Resultado: {'PASS' if passed else 'FAIL'}")
    print(f"JSON: {output_json}")
    print(f"CSV: {output_csv}")
    return 0 if passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
