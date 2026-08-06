#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
LEGACY / DIAGNÓSTICO

Este script construye retiros asignados horarios a partir de retiros 15min.

A partir de la metodología objetivo v0.2.0, esta salida NO debe alimentar
el cálculo productivo de DVC, porque agrega energía a hora antes de la
referenciación, pérdidas, modulación y valorización económica.

Uso permitido:
- reproducir la línea base v0.1.0;
- generar comparación metodológica;
- revisar diferencias contra la metodología quinceminutal;
- diagnóstico operativo.

La metodología productiva debe mantener retiros asignados en 15 minutos y
consolidar a hora solo después de valorizar.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


LOGGER = logging.getLogger("dvc_build_hourly_legacy")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")

LEGACY_NOTICE = (
    "Ejecución legacy: construir_retiros_asignados_1h.py agrega retiros 15min "
    "a resolución horaria antes de la valorización. Esta salida no debe alimentar "
    "la metodología productiva DVC v0.2.0."
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def find_project_root(start: Path) -> Path:
    start = start.resolve()

    for path in [start] + list(start.parents):
        if (path / "src").is_dir():
            return path

    return start.parent


def load_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"No existe archivo JSON: {path}")

    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"El archivo JSON está vacío: {path}")

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON inválido en {path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError(f"El JSON debe ser un objeto raíz: {path}")

    return data


def resolve_path(root: Path, maybe_rel: str) -> Path:
    path = Path(maybe_rel)
    return (root / path).resolve() if not path.is_absolute() else path.resolve()


def period_ids(period: str) -> tuple[str, str]:
    value = period.strip()

    match = PERIOD_RE.match(value)
    if match:
        yyyy = match.group("y")
        mm = match.group("m")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    match = YYYYMM_RE.match(value)
    if match:
        yyyy = match.group("y")
        mm = match.group("m")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    match = YYMM_RE.match(value)
    if match:
        yy = match.group("yy")
        mm = match.group("mm")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"20{yy}{mm}", f"{yy}{mm}"

    raise ValueError(
        f"Formato de periodo no reconocido: '{period}'. Usa 'YYYY-MM', 'YYYYMM' o 'YYMM'."
    )


def csv_encoding(encoding: str) -> str:
    normalized = encoding.lower().replace("_", "-")
    return "utf-8-sig" if normalized == "utf-8" else encoding


def normalize(value: Any) -> str:
    return str(value).strip().upper()


def parse_float(value: Any) -> float:
    text = str(value).strip().replace(",", ".")
    if text == "":
        return 0.0
    return float(text)


def parse_datetime_flexible(value: str) -> datetime:
    text = str(value).strip()

    if not text:
        raise ValueError("Fecha_Medicion vacía.")

    try:
        return datetime.fromisoformat(text.replace("Z", ""))
    except ValueError:
        pass

    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue

    raise ValueError(f"No se pudo parsear Fecha_Medicion: {value}")


def hour_correlative(dt: datetime) -> int:
    return ((dt.day - 1) * 24) + dt.hour + 1


def write_csv(
    path: Path,
    fieldnames: List[str],
    rows: List[Dict[str, Any]],
    delimiter: str = ";",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, delimiter=delimiter)
        writer.writeheader()

        for row in rows:
            writer.writerow(row)


def require_columns(fieldnames: List[str], required: set[str], *, source_name: str) -> None:
    missing = required - set(fieldnames)
    if missing:
        raise ValueError(
            f"Faltan columnas requeridas en {source_name}: {sorted(missing)} | "
            f"Columnas detectadas: {fieldnames}"
        )


def load_master(path: Path, delimiter: str = ";") -> Dict[str, Dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"No existe maestro de propietarios objetivo: {path}")

    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as file:
        reader = csv.DictReader(file, delimiter=delimiter)

        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado del maestro: {path}")

        required = {"nombre_corto", "zona_licitacion", "metodo_asignacion"}
        require_columns(list(reader.fieldnames), required, source_name=path.name)

        data: Dict[str, Dict[str, str]] = {}

        for row in reader:
            key = normalize(row["nombre_corto"])
            if not key:
                continue

            data[key] = {
                "nombre_corto": str(row["nombre_corto"]).strip(),
                "zona_licitacion": str(row["zona_licitacion"]).strip().upper(),
                "metodo_asignacion": str(row["metodo_asignacion"]).strip(),
            }

    if not data:
        raise ValueError(f"El maestro no contiene propietarios válidos: {path}")

    return data


def load_factors(path: Path, delimiter: str = ";") -> Dict[str, float]:
    if not path.exists():
        raise FileNotFoundError(f"No existe archivo de factores DX: {path}")

    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as file:
        reader = csv.DictReader(file, delimiter=delimiter)

        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado de factores: {path}")

        required = {"nombre_corto", "factor_licitacion_2025_02"}
        require_columns(list(reader.fieldnames), required, source_name=path.name)

        data: Dict[str, float] = {}

        for row in reader:
            key = normalize(row["nombre_corto"])
            if not key:
                continue

            data[key] = parse_float(row.get("factor_licitacion_2025_02", ""))

    if not data:
        raise ValueError(f"El archivo de factores DX no contiene registros válidos: {path}")

    return data


def construir_retiros_asignados_1h(
    retiros_15min_path: Path,
    master_map: Dict[str, Dict[str, str]],
    factors_map: Dict[str, float],
    output_z2_path: Path,
    output_z3_path: Path,
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
    incomplete_groups_path: Optional[Path] = None,
    summary_path: Optional[Path] = None,
    manifest_path: Optional[Path] = None,
    config_path: Optional[Path] = None,
    master_path: Optional[Path] = None,
    factors_path: Optional[Path] = None,
    log_every: int = 1_000_000,
) -> Dict[str, Any]:
    LOGGER.warning(LEGACY_NOTICE)

    if not retiros_15min_path.exists():
        raise FileNotFoundError(f"No existe archivo de retiros 15min: {retiros_15min_path}")

    required_cols = {
        "nombre_barra",
        "tension",
        "clave",
        "Cuarto de Hora",
        "Fecha_Medicion",
        "descripcion",
        "medida_3",
        "Zona",
        "Nombre_Corto",
    }

    aggregations: Dict[Tuple[str, str, str, str, int, str, str, str], Dict[str, Any]] = {}

    total_rows_read = 0
    total_energy_15min = 0.0
    total_energy_assigned = 0.0

    owners_seen: set[str] = set()
    factors_used: Dict[str, float] = {}
    registros_por_cuarto: Dict[str, int] = {}

    with retiros_15min_path.open(
        "r",
        encoding=csv_encoding(encoding),
        errors="replace",
        newline="",
    ) as file:
        reader = csv.DictReader(file, delimiter=delimiter)

        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado de retiros 15min: {retiros_15min_path}")

        require_columns(list(reader.fieldnames), required_cols, source_name=retiros_15min_path.name)

        for row in reader:
            total_rows_read += 1

            if log_every > 0 and total_rows_read % log_every == 0:
                LOGGER.info("Leídas %s filas de retiros 15min...", f"{total_rows_read:,}")

            nombre_corto_original = str(row["Nombre_Corto"]).strip()
            nombre_corto_norm = normalize(nombre_corto_original)

            if nombre_corto_norm not in master_map:
                raise ValueError(f"Nombre_Corto no existe en maestro: {nombre_corto_original}")

            if nombre_corto_norm not in factors_map:
                raise ValueError(f"Nombre_Corto no existe en factores DX: {nombre_corto_original}")

            meta = master_map[nombre_corto_norm]
            zona_licitacion = meta["zona_licitacion"].upper()
            factor = float(factors_map[nombre_corto_norm])

            dt = parse_datetime_flexible(row["Fecha_Medicion"])
            dt_hour = dt.replace(minute=0, second=0, microsecond=0)
            hora = hour_correlative(dt_hour)
            fecha_hour_str = dt_hour.strftime("%d-%m-%Y %H:%M")

            energia_15min = parse_float(row["medida_3"])
            energia_asignada = energia_15min * factor

            total_energy_15min += energia_15min
            total_energy_assigned += energia_asignada

            owners_seen.add(nombre_corto_norm)
            factors_used[nombre_corto_original] = factor

            cuarto_hora = str(row.get("Cuarto de Hora", "")).strip() or "sin_cuarto_hora"
            registros_por_cuarto[cuarto_hora] = registros_por_cuarto.get(cuarto_hora, 0) + 1

            key = (
                zona_licitacion,
                str(row["nombre_barra"]).strip(),
                str(row["tension"]).strip(),
                str(row["clave"]).strip(),
                hora,
                fecha_hour_str,
                str(row["descripcion"]).strip(),
                nombre_corto_original,
            )

            if key not in aggregations:
                aggregations[key] = {
                    "zona_licitacion": zona_licitacion,
                    "nombre_barra": str(row["nombre_barra"]).strip(),
                    "tension": str(row["tension"]).strip(),
                    "clave": str(row["clave"]).strip(),
                    "Hora": hora,
                    "Fecha_Medicion": fecha_hour_str,
                    "descripcion": str(row["descripcion"]).strip(),
                    "medida_3": 0.0,
                    "Nombre_Corto": nombre_corto_original,
                    "count_15min": 0,
                }

            aggregations[key]["medida_3"] += energia_asignada
            aggregations[key]["count_15min"] += 1

    output_fields = [
        "nombre_barra",
        "tension",
        "clave",
        "Hora",
        "Fecha_Medicion",
        "descripcion",
        "medida_3",
        "Nombre_Corto",
    ]

    z2_rows: List[Dict[str, Any]] = []
    z3_rows: List[Dict[str, Any]] = []
    incomplete_rows: List[Dict[str, Any]] = []

    for aggregation in aggregations.values():
        out_row = {
            "nombre_barra": aggregation["nombre_barra"],
            "tension": aggregation["tension"],
            "clave": aggregation["clave"],
            "Hora": aggregation["Hora"],
            "Fecha_Medicion": aggregation["Fecha_Medicion"],
            "descripcion": aggregation["descripcion"],
            "medida_3": f"{aggregation['medida_3']:.12f}",
            "Nombre_Corto": aggregation["Nombre_Corto"],
        }

        if aggregation["zona_licitacion"] == "Z2":
            z2_rows.append(out_row)
        elif aggregation["zona_licitacion"] == "Z3":
            z3_rows.append(out_row)
        else:
            raise ValueError(f"Zona de licitación no reconocida: {aggregation['zona_licitacion']}")

        if aggregation["count_15min"] != 4:
            incomplete_rows.append(
                {
                    "zona_licitacion": aggregation["zona_licitacion"],
                    "nombre_barra": aggregation["nombre_barra"],
                    "tension": aggregation["tension"],
                    "clave": aggregation["clave"],
                    "Hora": aggregation["Hora"],
                    "Fecha_Medicion": aggregation["Fecha_Medicion"],
                    "descripcion": aggregation["descripcion"],
                    "Nombre_Corto": aggregation["Nombre_Corto"],
                    "registros_15min_encontrados": aggregation["count_15min"],
                    "medida_3_1h_asignada": f"{aggregation['medida_3']:.12f}",
                }
            )

    z2_rows.sort(key=lambda item: (int(item["Hora"]), item["Nombre_Corto"], item["clave"]))
    z3_rows.sort(key=lambda item: (int(item["Hora"]), item["Nombre_Corto"], item["clave"]))
    incomplete_rows.sort(
        key=lambda item: (
            item["zona_licitacion"],
            int(item["Hora"]),
            item["Nombre_Corto"],
            item["clave"],
        )
    )

    write_csv(output_z2_path, output_fields, z2_rows, delimiter=delimiter)
    write_csv(output_z3_path, output_fields, z3_rows, delimiter=delimiter)

    if incomplete_groups_path is not None:
        write_csv(
            incomplete_groups_path,
            [
                "zona_licitacion",
                "nombre_barra",
                "tension",
                "clave",
                "Hora",
                "Fecha_Medicion",
                "descripcion",
                "Nombre_Corto",
                "registros_15min_encontrados",
                "medida_3_1h_asignada",
            ],
            incomplete_rows,
            delimiter=delimiter,
        )

    summary = {
        "created_at_utc": _utc_now_iso(),
        "methodology": {
            "status": "legacy",
            "script_role": "comparacion_metodologica",
            "source_granularity": "15min",
            "output_granularity": "1h",
            "aggregation_timing": "antes_de_referenciacion_perdidas_modulacion_y_valorizacion",
            "productive_for_v0_2_0": False,
            "legacy_reason": (
                "La metodología quinceminutal nueva no debe agregar retiros a hora "
                "antes de calcular energía equivalente ni DVC."
            ),
        },
        "total_rows_read_15min": total_rows_read,
        "total_rows_output_z2": len(z2_rows),
        "total_rows_output_z3": len(z3_rows),
        "total_rows_output_total": len(z2_rows) + len(z3_rows),
        "grupos_horarios": len(aggregations),
        "grupos_incompletos": len(incomplete_rows),
        "retiros_unicos_z2": len({row["clave"] for row in z2_rows}),
        "retiros_unicos_z3": len({row["clave"] for row in z3_rows}),
        "owners_seen": len(owners_seen),
        "total_energy_15min_raw": total_energy_15min,
        "total_energy_1h_assigned": total_energy_assigned,
        "registros_por_cuarto_hora": dict(sorted(registros_por_cuarto.items())),
    }

    if summary_path is not None:
        summary_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "methodology": {
            "status": "legacy",
            "script_role": "comparacion_metodologica",
            "source_granularity": "15min",
            "output_granularity": "1h",
            "aggregation": "sumatoria_de_4_intervalos_15min_a_hora",
            "aggregation_timing": "previa_a_valorizacion",
            "productive_for_v0_2_0": False,
            "warning": LEGACY_NOTICE,
        },
        "inputs": {
            "retiros_15min": str(retiros_15min_path),
            "master": str(master_path) if master_path else None,
            "factores_dx": str(factors_path) if factors_path else None,
            "config": str(config_path) if config_path else None,
        },
        "outputs": {
            "z2": str(output_z2_path),
            "z3": str(output_z3_path),
            "incomplete_groups": str(incomplete_groups_path) if incomplete_groups_path else None,
            "summary": str(summary_path) if summary_path else None,
            "manifest": str(manifest_path) if manifest_path else None,
        },
        "metrics": {
            "total_rows_read_15min": total_rows_read,
            "total_rows_output_z2": len(z2_rows),
            "total_rows_output_z3": len(z3_rows),
            "total_rows_output_total": len(z2_rows) + len(z3_rows),
            "grupos_horarios": len(aggregations),
            "grupos_incompletos": len(incomplete_rows),
            "retiros_unicos_z2": len({row["clave"] for row in z2_rows}),
            "retiros_unicos_z3": len({row["clave"] for row in z3_rows}),
            "owners_seen": len(owners_seen),
            "registros_por_cuarto_hora": dict(sorted(registros_por_cuarto.items())),
        },
        "factor_assignment": {
            "owners_with_factor": len(factors_used),
        },
    }

    if manifest_path is not None:
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    return {
        "summary": summary,
        "manifest": manifest,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "LEGACY: construye retiros asignados horarios 1h para comparación metodológica. "
            "No debe alimentar el cálculo productivo DVC v0.2.0."
        )
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--periodo", type=str, help="Periodo YYYY-MM o YYYYMM.")
    group.add_argument("--yymm", type=str, help="Periodo YYMM.")

    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Ruta config JSON. Default: <repo>/config/dvc_transform_retiros.json",
    )
    parser.add_argument("--log-level", type=str, default="INFO", help="DEBUG, INFO, WARNING, ERROR")

    return parser


def main() -> None:
    args = build_arg_parser().parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    LOGGER.warning(LEGACY_NOTICE)

    periodo_input = args.yymm.strip() if args.yymm else args.periodo.strip()
    yyyymm, _ = period_ids(periodo_input)

    repo_root = find_project_root(Path(__file__).resolve().parent)

    config_path = (
        Path(args.config).resolve()
        if args.config
        else (repo_root / "config" / "dvc_transform_retiros.json").resolve()
    )
    cfg = load_json(config_path)
    LOGGER.info("Config cargado: %s", config_path)

    paths_cfg = cfg.get("paths") or {}
    processed_dir = resolve_path(repo_root, str(paths_cfg.get("processed_dir", "data/processed")))
    inputs_master_dir = resolve_path(repo_root, str(paths_cfg.get("inputs_master_dir", "inputs/master")))

    input_cfg = cfg.get("input") or {}
    retiros_stage_subdir = str(input_cfg.get("retiros_stage_subdir", "retiros")).strip()
    retiros_filename = str(
        input_cfg.get("retiros_filename_template", "retiros_licitacion_15min__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    owners_master_subdir = str(input_cfg.get("owners_master_subdir", "dvc")).strip()
    owners_master_filename = str(
        input_cfg.get("owners_master_filename", "propietarios_objetivo_licitacion_2025_02.csv")
    ).strip()
    delimiter = str(input_cfg.get("delimiter", ";"))
    encoding = str(input_cfg.get("encoding", "utf-8"))

    output_cfg = cfg.get("output") or {}
    domain_subdir = str(output_cfg.get("domain_subdir", "dvc")).strip()
    stage_subdir_asignacion = str(output_cfg.get("stage_subdir_asignacion", "asignacion")).strip()
    stage_subdir_retiros_asignados_1h = str(
        output_cfg.get("stage_subdir_retiros_asignados_1h", "retiros_asignados_1h")
    ).strip()

    factors_filename = str(
        output_cfg.get("factors_filename_template", "factores_asignacion_dx__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    z2_filename = str(
        output_cfg.get("z2_filename_template", "retiros_asignados_1h__z2__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    z3_filename = str(
        output_cfg.get("z3_filename_template", "retiros_asignados_1h__z3__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    incomplete_filename = str(
        output_cfg.get(
            "incomplete_groups_filename_template",
            "retiros_asignados_1h__{yyyymm}__grupos_incompletos.csv",
        )
    ).format(yyyymm=yyyymm)
    summary_filename = str(
        output_cfg.get(
            "assigned_summary_filename_template",
            "retiros_asignados_1h__{yyyymm}__resumen.json",
        )
    ).format(yyyymm=yyyymm)
    manifest_filename = str(
        output_cfg.get(
            "assigned_manifest_filename_template",
            "retiros_asignados_1h__{yyyymm}__manifest.json",
        )
    ).format(yyyymm=yyyymm)

    retiros_15min_path = (
        processed_dir / yyyymm / domain_subdir / retiros_stage_subdir / retiros_filename
    ).resolve()
    master_path = (inputs_master_dir / owners_master_subdir / owners_master_filename).resolve()
    factors_path = (
        processed_dir / yyyymm / domain_subdir / stage_subdir_asignacion / factors_filename
    ).resolve()

    output_dir = (
        processed_dir / yyyymm / domain_subdir / stage_subdir_retiros_asignados_1h
    ).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    output_z2_path = output_dir / z2_filename
    output_z3_path = output_dir / z3_filename
    incomplete_groups_path = output_dir / incomplete_filename
    summary_path = output_dir / summary_filename
    manifest_path = output_dir / manifest_filename

    master_map = load_master(master_path, delimiter=delimiter)
    factors_map = load_factors(factors_path, delimiter=delimiter)

    result = construir_retiros_asignados_1h(
        retiros_15min_path=retiros_15min_path,
        master_map=master_map,
        factors_map=factors_map,
        output_z2_path=output_z2_path,
        output_z3_path=output_z3_path,
        delimiter=delimiter,
        encoding=encoding,
        incomplete_groups_path=incomplete_groups_path,
        summary_path=summary_path,
        manifest_path=manifest_path,
        config_path=config_path,
        master_path=master_path,
        factors_path=factors_path,
    )

    LOGGER.info("Retiros asignados 1h legacy OK")
    LOGGER.info("Resumen: %s", result["summary"])
    LOGGER.warning(
        "Salida legacy generada. No usar como insumo productivo del DVC v0.2.0."
    )


if __name__ == "__main__":
    main()
