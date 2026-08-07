"""Valida paridad DVC 2026S1 entre el motor modular y resultados aprobados."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import asdict, dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from licitacion_2025_02.application.project_configuration import (
    ProjectConfiguration,
    load_project_configuration,
)
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.dvc import calculate_dvc_interval
from licitacion_2025_02.domain.energy import convention_from_values
from licitacion_2025_02.domain.period import Period
from licitacion_2025_02.infrastructure.config import write_json_atomic
from licitacion_2025_02.infrastructure.csv_io import (
    get_first,
    normalize_text,
    open_csv_reader,
    write_csv,
)
from licitacion_2025_02.infrastructure.paths import find_project_root

MONTHS = tuple(f"2026{month:02d}" for month in range(1, 7))
ENERGY_TOLERANCE_MWH = Decimal("1e-6")
DVC_TOLERANCE_USD = Decimal("1e-6")


@dataclass(frozen=True, slots=True)
class MonthParity:
    """Resultado mensual de la regresión DVC."""

    period: str
    hours_expected: int
    hours_observed: int
    energy_z2_delta_mwh: str
    energy_z3_delta_mwh: str
    dvc_z2_delta_usd: str
    dvc_z3_delta_usd: str
    dvc_total_delta_usd: str
    max_hourly_dvc_delta_usd: str
    status: str


@dataclass(slots=True)
class HourlyAccumulator:
    """Acumulador mutable interno para energía y DVC de una hora."""

    energy_mwh: Decimal = Decimal("0")
    dvc_usd: Decimal = Decimal("0")


def _load_mai(path: Path) -> dict[str, Decimal]:
    result: dict[str, Decimal] = {}
    with open_csv_reader(path, delimiter=";", encoding="utf-8") as reader:
        for row_number, row in enumerate(reader, start=2):
            interval = str(get_first(row, ("intervalo_operacional",))).strip()
            if not interval:
                raise ValueError(f"MAi sin intervalo en {path}, fila {row_number}.")
            if interval in result:
                raise ValueError(f"MAi duplicado para {interval} en {path}.")
            result[interval] = Decimal(
                str(get_first(row, ("mai_usd_mwh", "MAi"))).replace(",", ".")
            )
    return result


def _modulation_maps(
    project: ProjectConfiguration,
    period: str,
) -> tuple[dict[str, Decimal], dict[ZoneId, Decimal]]:
    factors = {
        normalize_text(f"{item.bar_name} {item.tension_kv}"): item.factor_energy
        for item in project.modulation_factors(period)
    }
    offer = {
        zone: factors[normalize_text(project.offer_point(zone).modulation_bar_name)]
        for zone in (ZoneId.Z2, ZoneId.Z3)
    }
    return factors, offer


def _calculate_hourly(
    *,
    project: ProjectConfiguration,
    period: str,
    zone: ZoneId,
    energy_path: Path,
    mai_path: Path,
) -> dict[tuple[str, int], tuple[Decimal, Decimal]]:
    mai = _load_mai(mai_path)
    factors, offer_factors = _modulation_maps(project, period)
    convention = convention_from_values(
        kwh_per_mwh=project.contract.dvc.kwh_per_mwh,
        withdrawal_sign_multiplier=project.contract.dvc.withdrawal_sign_multiplier,
    )
    hourly: defaultdict[tuple[str, int], HourlyAccumulator] = defaultdict(HourlyAccumulator)

    with open_csv_reader(energy_path, delimiter=";", encoding="utf-8") as reader:
        for row_number, row in enumerate(reader, start=2):
            interval = str(get_first(row, ("intervalo_operacional",))).strip()
            if interval not in mai:
                raise ValueError(
                    f"No existe MAi para {interval} en {energy_path}, fila {row_number}."
                )
            bar = str(
                get_first(
                    row,
                    (
                        "barra_punto_compra",
                        "barra_pto_compra",
                        "Barra_Pto_Compra",
                    ),
                )
            ).strip()
            normalized_bar = normalize_text(bar)
            if normalized_bar not in factors:
                raise ValueError(f"No existe modulación para {bar!r}.")

            energy_kwh = Decimal(
                str(
                    get_first(
                        row,
                        (
                            "energia_punto_compra_kwh",
                            "energia_pto_compra_kwh",
                        ),
                    )
                ).replace(",", ".")
            )
            calculation = calculate_dvc_interval(
                purchase_point_energy_kwh=energy_kwh,
                purchase_point_modulation=factors[normalized_bar],
                offer_point_modulation=offer_factors[zone],
                mai_usd_mwh=mai[interval],
                convention=convention,
            )
            key = (
                str(get_first(row, ("fecha_operacional",))).strip(),
                int(float(str(get_first(row, ("hora_operacional",))).replace(",", "."))),
            )
            hourly[key].energy_mwh += calculation.equivalent_energy_mwh
            hourly[key].dvc_usd += calculation.dvc_usd

    return {key: (value.energy_mwh, value.dvc_usd) for key, value in hourly.items()}


def _load_baseline_hourly(path: Path) -> dict[tuple[str, int], dict[str, Decimal]]:
    result: dict[tuple[str, int], dict[str, Decimal]] = {}
    with open_csv_reader(path, delimiter=";", encoding="utf-8") as reader:
        for row in reader:
            key = (
                str(get_first(row, ("fecha_operacional", "fecha"))).strip(),
                int(float(str(get_first(row, ("hora_operacional", "hora"))).replace(",", "."))),
            )
            result[key] = {
                "energy_z2": Decimal(
                    str(
                        get_first(
                            row,
                            ("energia_equivalente_z2_mwh", "energia_eq_z2_mwh"),
                        )
                    ).replace(",", ".")
                ),
                "energy_z3": Decimal(
                    str(
                        get_first(
                            row,
                            ("energia_equivalente_z3_mwh", "energia_eq_z3_mwh"),
                        )
                    ).replace(",", ".")
                ),
                "dvc_z2": Decimal(str(get_first(row, ("dvc_z2_usd",))).replace(",", ".")),
                "dvc_z3": Decimal(str(get_first(row, ("dvc_z3_usd",))).replace(",", ".")),
                "dvc_total": Decimal(str(get_first(row, ("dvc_total_usd",))).replace(",", ".")),
            }
    return result


def _month_parity(root: Path, project: ProjectConfiguration, period: str) -> MonthParity:
    ma_dir = root / "data" / "processed" / period / "ma" / "mai_15min"
    energy_dir = root / "data" / "processed" / period / "dvc" / "pto_compra_15min"
    report_dir = root / "reports" / "dvc" / period

    z2 = _calculate_hourly(
        project=project,
        period=period,
        zone=ZoneId.Z2,
        energy_path=energy_dir / f"energia_pto_compra_15min__z2__{period}.csv",
        mai_path=ma_dir / f"mai_15min__z2__{period}.csv",
    )
    z3 = _calculate_hourly(
        project=project,
        period=period,
        zone=ZoneId.Z3,
        energy_path=energy_dir / f"energia_pto_compra_15min__z3__{period}.csv",
        mai_path=ma_dir / f"mai_15min__z3__{period}.csv",
    )
    baseline = _load_baseline_hourly(report_dir / f"dvc_horario__{period}.csv")

    keys = sorted(set(z2) | set(z3) | set(baseline))
    max_hourly = Decimal("0")
    new_energy_z2 = Decimal("0")
    new_energy_z3 = Decimal("0")
    new_dvc_z2 = Decimal("0")
    new_dvc_z3 = Decimal("0")
    old_energy_z2 = Decimal("0")
    old_energy_z3 = Decimal("0")
    old_dvc_z2 = Decimal("0")
    old_dvc_z3 = Decimal("0")

    for key in keys:
        energy_z2, dvc_z2 = z2.get(key, (Decimal("0"), Decimal("0")))
        energy_z3, dvc_z3 = z3.get(key, (Decimal("0"), Decimal("0")))
        old = baseline.get(
            key,
            {
                "energy_z2": Decimal("0"),
                "energy_z3": Decimal("0"),
                "dvc_z2": Decimal("0"),
                "dvc_z3": Decimal("0"),
                "dvc_total": Decimal("0"),
            },
        )
        new_total = dvc_z2 + dvc_z3
        max_hourly = max(max_hourly, abs(new_total - old["dvc_total"]))
        new_energy_z2 += energy_z2
        new_energy_z3 += energy_z3
        new_dvc_z2 += dvc_z2
        new_dvc_z3 += dvc_z3
        old_energy_z2 += old["energy_z2"]
        old_energy_z3 += old["energy_z3"]
        old_dvc_z2 += old["dvc_z2"]
        old_dvc_z3 += old["dvc_z3"]

    energy_z2_delta = new_energy_z2 - old_energy_z2
    energy_z3_delta = new_energy_z3 - old_energy_z3
    dvc_z2_delta = new_dvc_z2 - old_dvc_z2
    dvc_z3_delta = new_dvc_z3 - old_dvc_z3
    dvc_total_delta = dvc_z2_delta + dvc_z3_delta
    expected_hours = int(
        str(project.expected_calendar_profile(period)["expected_operational_hours"])
    )
    passed = (
        len(keys) == expected_hours
        and abs(energy_z2_delta) <= ENERGY_TOLERANCE_MWH
        and abs(energy_z3_delta) <= ENERGY_TOLERANCE_MWH
        and abs(dvc_z2_delta) <= DVC_TOLERANCE_USD
        and abs(dvc_z3_delta) <= DVC_TOLERANCE_USD
        and max_hourly <= DVC_TOLERANCE_USD
    )
    return MonthParity(
        period=period,
        hours_expected=expected_hours,
        hours_observed=len(keys),
        energy_z2_delta_mwh=str(energy_z2_delta),
        energy_z3_delta_mwh=str(energy_z3_delta),
        dvc_z2_delta_usd=str(dvc_z2_delta),
        dvc_z3_delta_usd=str(dvc_z3_delta),
        dvc_total_delta_usd=str(dvc_total_delta),
        max_hourly_dvc_delta_usd=str(max_hourly),
        status="PASS" if passed else "FAIL",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("_runs/fase7_paridad_dvc"),
    )
    parser.add_argument(
        "--period",
        action="append",
        dest="periods",
        default=None,
        help=("Período YYYY-MM o YYYYMM. Puede repetirse. Por defecto valida enero-junio de 2026."),
    )
    return parser


def main() -> int:
    args = build_parser().parse_args()
    root = find_project_root(Path(__file__).resolve())
    project = load_project_configuration(root)
    results: list[MonthParity] = []
    periods = tuple(Period.parse(value).yyyymm for value in (args.periods or MONTHS))

    for period in periods:
        print(f"[DVC] Validando {Period.parse(period).iso}...", flush=True)
        result = _month_parity(root, project, period)
        results.append(result)
        print(f"[DVC] {period}: {result.status}", flush=True)

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "status": "PASS" if all(item.status == "PASS" for item in results) else "FAIL",
        "months": [asdict(item) for item in results],
        "tolerances": {
            "energy_mwh": str(ENERGY_TOLERANCE_MWH),
            "dvc_usd": str(DVC_TOLERANCE_USD),
        },
    }
    write_json_atomic(output_dir / "paridad_dvc_2026s1.json", payload)
    write_csv(
        output_dir / "paridad_dvc_2026s1.csv",
        tuple(asdict(results[0])),
        (asdict(item) for item in results),
        delimiter=";",
        atomic=True,
    )
    return 0 if payload["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
