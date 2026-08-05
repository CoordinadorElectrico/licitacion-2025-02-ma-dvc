#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""Genera el baseline económico validado 2026S1.

Este programa es una utilidad de preparación de la versión 0.4.0. Lee las
salidas validadas internamente de enero a junio de 2026, calcula totales con Decimal y
escribe tests/golden/2026S1/expected_totals.json.

No modifica datos, reportes ni código productivo.
"""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
from decimal import Decimal, getcontext
from pathlib import Path
from typing import Any

getcontext().prec = 40

PERIODS = tuple(f"2026{month:02d}" for month in range(1, 7))
ENGINE_COMMIT = "c555d4fcaa3b5b94ad8929791c3db8b5b8026bff"
OUTPUT_PATH = Path("tests/golden/2026S1/expected_totals.json")
QUANT_12 = Decimal("0.000000000001")


def sha256_file(path: Path) -> str:
    if not path.exists():
        raise FileNotFoundError(f"No existe archivo de referencia: {path}")

    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def git_output(*args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        text=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Falló git {' '.join(args)}\n{result.stdout}\n{result.stderr}"
        )
    return result.stdout.strip()


def load_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    if not path.exists():
        raise FileNotFoundError(f"No existe: {path}")

    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, delimiter=";")
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado: {path}")
        rows = list(reader)

    if not rows:
        raise ValueError(f"Archivo sin filas: {path}")

    return list(reader.fieldnames), rows


def require_columns(path: Path, fieldnames: list[str], required: set[str]) -> None:
    missing = required - set(fieldnames)
    if missing:
        raise ValueError(f"Faltan columnas en {path}: {sorted(missing)}")


def decimal_sum(rows: list[dict[str, str]], column: str) -> Decimal:
    return sum((Decimal(row[column]) for row in rows), start=Decimal("0"))


def indexed_price_from_mai(path: Path) -> tuple[Decimal, int]:
    """Obtiene PrecioEnergía a partir del esquema v0.3.

    En v0.3 la columna `precio_contrato_usd_mwh` contiene en realidad PCi.
    Por ello, para el baseline se usa la identidad:

        PrecioEnergía = PCi - MAi
    """

    fieldnames, rows = load_csv(path)
    require_columns(
        path,
        fieldnames,
        {
            "precio_contrato_usd_mwh",
            "mai_usd_mwh",
            "intervalo_operacional",
        },
    )

    prices = {
        (
            Decimal(row["precio_contrato_usd_mwh"])
            - Decimal(row["mai_usd_mwh"])
        ).quantize(QUANT_12)
        for row in rows
    }

    if len(prices) != 1:
        preview = sorted(prices)[:10]
        raise ValueError(
            f"El precio indexado no es único en {path}: "
            f"{len(prices)} valores; muestra={preview}"
        )

    intervals = {row["intervalo_operacional"] for row in rows}
    if len(intervals) != len(rows):
        raise ValueError(f"Existen intervalos duplicados en {path}")

    return next(iter(prices)), len(rows)


def hash_if_exists(path: Path) -> dict[str, str] | None:
    if not path.exists():
        return None
    return {"path": path.as_posix(), "sha256": sha256_file(path)}


def main() -> None:
    repo_root = Path(git_output("rev-parse", "--show-toplevel")).resolve()
    current_commit = git_output("rev-parse", "HEAD")
    branch = git_output("branch", "--show-current") or "detached-head"

    payload: dict[str, Any] = {
        "schema_version": "1.0.0",
        "baseline_id": "ma_dvc_2026s1_validated_v0.3.1",
        "description": (
            "Baseline técnico validado internamente de enero a junio de 2026 para "
            "pruebas de regresión de la versión 0.4.0."
        ),
        "source": {
            "engine_git_commit": ENGINE_COMMIT,
            "reference_state_git_commit": current_commit,
            "reference_state_branch": branch,
            "release_target": "v0.3.1",
            "methodology_id": "ma_dvc_15min_valoriza_luego_agrega",
            "calendar_extension": "calendario_operacional_v0_3_0",
            "v03_schema_note": (
                "La columna precio_contrato_usd_mwh de MAi v0.3 representa PCi; "
                "el precio indexado se deriva como PCi - MAi."
            ),
        },
        "tolerances": {
            "energy_mwh_abs": "0.000001",
            "dvc_usd_abs": "0.01",
            "indexed_price_usd_mwh_abs": "0.000000001",
            "interval_count_abs": 0,
            "hour_count_abs": 0,
        },
        "periods": {},
    }

    for period in PERIODS:
        dvc_hourly = repo_root / "reports" / "dvc" / period / f"dvc_horario__{period}.csv"
        dvc_15min = repo_root / "reports" / "dvc" / period / f"dvc_15min__{period}.csv"

        fieldnames, hourly_rows = load_csv(dvc_hourly)
        require_columns(
            dvc_hourly,
            fieldnames,
            {
                "energia_eq_z2_mwh",
                "energia_eq_z3_mwh",
                "dvc_z2_usd",
                "dvc_z3_usd",
                "dvc_total_usd",
            },
        )

        energy_z2 = decimal_sum(hourly_rows, "energia_eq_z2_mwh")
        energy_z3 = decimal_sum(hourly_rows, "energia_eq_z3_mwh")
        dvc_z2 = decimal_sum(hourly_rows, "dvc_z2_usd")
        dvc_z3 = decimal_sum(hourly_rows, "dvc_z3_usd")
        dvc_total = decimal_sum(hourly_rows, "dvc_total_usd")

        if abs(dvc_total - (dvc_z2 + dvc_z3)) > Decimal("0.000001"):
            raise ValueError(
                f"{period}: DVC total no coincide con Z2 + Z3: "
                f"{dvc_total} vs {dvc_z2 + dvc_z3}"
            )

        mai_z2 = (
            repo_root
            / "data"
            / "processed"
            / period
            / "ma"
            / "mai_15min"
            / f"mai_15min__z2__{period}.csv"
        )
        mai_z3 = (
            repo_root
            / "data"
            / "processed"
            / period
            / "ma"
            / "mai_15min"
            / f"mai_15min__z3__{period}.csv"
        )

        price_z2, intervals_z2 = indexed_price_from_mai(mai_z2)
        price_z3, intervals_z3 = indexed_price_from_mai(mai_z3)

        if price_z2 != price_z3:
            raise ValueError(
                f"{period}: precio indexado distinto por zona: "
                f"Z2={price_z2}; Z3={price_z3}"
            )

        payload["periods"][period] = {
            "operational_hours": len(hourly_rows),
            "operational_intervals": {
                "z2": intervals_z2,
                "z3": intervals_z3,
            },
            "indexed_energy_price_usd_mwh": str(price_z2),
            "equivalent_energy_mwh": {
                "z2": str(energy_z2),
                "z3": str(energy_z3),
                "total": str(energy_z2 + energy_z3),
            },
            "dvc_usd": {
                "z2": str(dvc_z2),
                "z3": str(dvc_z3),
                "total": str(dvc_total),
            },
            "validated_output_artifacts": {
                "dvc_horario": {
                    "path": dvc_hourly.relative_to(repo_root).as_posix(),
                    "sha256": sha256_file(dvc_hourly),
                },
                "dvc_15min": {
                    "path": dvc_15min.relative_to(repo_root).as_posix(),
                    "sha256": sha256_file(dvc_15min),
                },
            },
        }

    payload["semester_totals"] = {
        "operational_hours": sum(
            item["operational_hours"] for item in payload["periods"].values()
        ),
        "equivalent_energy_mwh": {
            zone: str(
                sum(
                    (
                        Decimal(item["equivalent_energy_mwh"][zone])
                        for item in payload["periods"].values()
                    ),
                    start=Decimal("0"),
                )
            )
            for zone in ("z2", "z3", "total")
        },
        "dvc_usd": {
            zone: str(
                sum(
                    (
                        Decimal(item["dvc_usd"][zone])
                        for item in payload["periods"].values()
                    ),
                    start=Decimal("0"),
                )
            )
            for zone in ("z2", "z3", "total")
        },
    }

    reference_paths = {
        "ma_template": repo_root / "templates" / "ma" / "MA_Licitacion2025_02_template.xlsx",
        "losses_2026": (
            repo_root
            / "inputs"
            / "annual"
            / "2026"
            / "dvc"
            / "perdidas_zonales"
            / "2026-ART-Perdidas Zonales.xlsx"
        ),
        "fr_2026s1": (
            repo_root
            / "inputs"
            / "semester"
            / "2026S1"
            / "dvc"
            / "factores_referenciacion"
            / "FR_Tablas_1erSem2026.xlsx"
        ),
        "purchase_points_2026s1": (
            repo_root
            / "inputs"
            / "semester"
            / "2026S1"
            / "dvc"
            / "puntos_compra"
            / "puntos_compra_licitacion_2025_02__2026S1.csv"
        ),
        "withdrawal_bar_dictionary_2026s1": (
            repo_root
            / "inputs"
            / "semester"
            / "2026S1"
            / "dvc"
            / "diccionario_barras_retiro"
            / "diccionario_barras_retiro_fr__2026S1.csv"
        ),
        "cge_restrictions_2026": (
            repo_root
            / "inputs"
            / "annual"
            / "2026"
            / "dvc"
            / "restricciones_cge"
            / "restricciones_puntos_compra_cge__2026.csv"
        ),
        "target_owners": (
            repo_root
            / "inputs"
            / "master"
            / "dvc"
            / "propietarios_objetivo_licitacion_2025_02.csv"
        ),
    }

    payload["reference_inputs"] = {
        name: {
            "path": path.relative_to(repo_root).as_posix(),
            "sha256": sha256_file(path),
        }
        for name, path in reference_paths.items()
    }

    payload["monthly_input_hashes"] = {}
    for period in PERIODS:
        yymm = period[2:]
        monthly_files = {
            "dx_assignment": (
                repo_root
                / "inputs"
                / "monthly"
                / period
                / "dvc"
                / "asignacion_dx"
                / f"Asignacion DX {yymm}Def.csv"
            ),
            "purchase_point_modulation": (
                repo_root
                / "inputs"
                / "monthly"
                / period
                / "dvc"
                / "modulacion"
                / f"modulacion_puntos_compra__{period}.csv"
            ),
        }

        payload["monthly_input_hashes"][period] = {
            name: {
                "path": path.relative_to(repo_root).as_posix(),
                "sha256": sha256_file(path),
            }
            for name, path in monthly_files.items()
        }

    payload["limitations"] = [
        "Los balances raw de gran tamaño no se hashean en esta fase.",
        "Los hashes de Excel y manifests generados no se usan como aserción numérica por contener metadatos variables.",
        "Las aserciones de regresión se basan en totales, conteos, precios y tolerancias explícitas.",
    ]

    destination = repo_root / OUTPUT_PATH
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"Baseline generado: {destination}")
    print(
        "DVC S1 [US$]:",
        payload["semester_totals"]["dvc_usd"]["total"],
    )
    print(
        "Eeq S1 [MWh]:",
        payload["semester_totals"]["equivalent_energy_mwh"]["total"],
    )


if __name__ == "__main__":
    main()
