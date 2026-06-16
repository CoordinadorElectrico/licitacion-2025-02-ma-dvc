#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple


LOGGER = logging.getLogger("dvc_build_hourly")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def find_project_root(start: Path) -> Path:
    start = start.resolve()
    for p in [start] + list(start.parents):
        if (p / "src").is_dir():
            return p
    return start.parent


def load_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"No existe: {path}")
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"El JSON está vacío: {path}")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"El JSON debe ser un objeto raíz: {path}")
    return data


def resolve_path(root: Path, maybe_rel: str) -> Path:
    p = Path(maybe_rel)
    return (root / p).resolve() if not p.is_absolute() else p.resolve()


def period_ids(period: str) -> tuple[str, str]:
    s = period.strip()

    m = PERIOD_RE.match(s)
    if m:
        yyyy = m.group("y")
        mm = m.group("m")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    m = YYYYMM_RE.match(s)
    if m:
        yyyy = m.group("y")
        mm = m.group("m")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    m = YYMM_RE.match(s)
    if m:
        yy = m.group("yy")
        mm = m.group("mm")
        return f"20{yy}{mm}", f"{yy}{mm}"

    raise ValueError(f"Periodo no reconocido: {period}")


def normalize(value: Any) -> str:
    return str(value).strip().upper()


def parse_datetime_flexible(value: str) -> datetime:
    s = str(value).strip()
    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f"No se pudo parsear Fecha_Medicion: {value}")


def hour_correlative(dt: datetime) -> int:
    return ((dt.day - 1) * 24) + dt.hour + 1


def write_csv(path: Path, fieldnames: List[str], rows: List[Dict[str, Any]], delimiter: str = ";") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=delimiter)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def load_master(path: Path, delimiter: str = ";") -> Dict[str, Dict[str, str]]:
    with path.open("r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado del maestro: {path}")
        required = {"nombre_corto", "zona_licitacion", "metodo_asignacion"}
        missing = required - set(reader.fieldnames)
        if missing:
            raise ValueError(f"Faltan columnas en maestro: {sorted(missing)}")

        data: Dict[str, Dict[str, str]] = {}
        for row in reader:
            key = normalize(row["nombre_corto"])
            data[key] = {
                "nombre_corto": str(row["nombre_corto"]).strip(),
                "zona_licitacion": str(row["zona_licitacion"]).strip(),
                "metodo_asignacion": str(row["metodo_asignacion"]).strip(),
            }
        return data


def load_factors(path: Path, delimiter: str = ";") -> Dict[str, float]:
    with path.open("r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado de factores: {path}")
        required = {"nombre_corto", "factor_licitacion_2025_02"}
        missing = required - set(reader.fieldnames)
        if missing:
            raise ValueError(f"Faltan columnas en factores: {sorted(missing)}")

        data: Dict[str, float] = {}
        for row in reader:
            key = normalize(row["nombre_corto"])
            factor = float(str(row["factor_licitacion_2025_02"]).strip() or "0")
            data[key] = factor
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
    incomplete_groups_path: Path | None = None,
    summary_path: Path | None = None,
    manifest_path: Path | None = None,
    log_every: int = 1_000_000,
) -> Dict[str, Any]:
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

    aggregations: Dict[Tuple[str, str, str, str, int, str, str], Dict[str, Any]] = {}
    total_rows_read = 0

    with retiros_15min_path.open("r", encoding=encoding, errors="replace", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado de retiros 15min: {retiros_15min_path}")

        missing = required_cols - set(reader.fieldnames)
        if missing:
            raise ValueError(f"Faltan columnas en retiros 15min: {sorted(missing)}")

        for row in reader:
            total_rows_read += 1
            if total_rows_read % log_every == 0:
                LOGGER.info("Leídas %s filas de retiros 15min...", f"{total_rows_read:,}")

            nombre_corto_original = str(row["Nombre_Corto"]).strip()
            nombre_corto_norm = normalize(nombre_corto_original)

            if nombre_corto_norm not in master_map:
                raise ValueError(f"Nombre_Corto no existe en maestro: {nombre_corto_original}")

            if nombre_corto_norm not in factors_map:
                raise ValueError(f"Nombre_Corto no existe en factores DX: {nombre_corto_original}")

            meta = master_map[nombre_corto_norm]
            zona_licitacion = meta["zona_licitacion"]
            factor = factors_map[nombre_corto_norm]

            dt = parse_datetime_flexible(row["Fecha_Medicion"])
            dt_hour = dt.replace(minute=0, second=0, microsecond=0)
            hora = hour_correlative(dt_hour)
            fecha_hour_str = dt_hour.strftime("%d-%m-%Y %H:%M")

            energia_15min = float(str(row["medida_3"]).strip() or "0")
            energia_asignada = energia_15min * factor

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

    for _, agg in aggregations.items():
        out_row = {
            "nombre_barra": agg["nombre_barra"],
            "tension": agg["tension"],
            "clave": agg["clave"],
            "Hora": agg["Hora"],
            "Fecha_Medicion": agg["Fecha_Medicion"],
            "descripcion": agg["descripcion"],
            "medida_3": f"{agg['medida_3']:.12f}",
            "Nombre_Corto": agg["Nombre_Corto"],
        }

        if agg["zona_licitacion"] == "Z2":
            z2_rows.append(out_row)
        elif agg["zona_licitacion"] == "Z3":
            z3_rows.append(out_row)
        else:
            raise ValueError(f"Zona de licitación no reconocida: {agg['zona_licitacion']}")

        if agg["count_15min"] != 4:
            incomplete_rows.append({
                "zona_licitacion": agg["zona_licitacion"],
                "nombre_barra": agg["nombre_barra"],
                "tension": agg["tension"],
                "clave": agg["clave"],
                "Hora": agg["Hora"],
                "Fecha_Medicion": agg["Fecha_Medicion"],
                "descripcion": agg["descripcion"],
                "Nombre_Corto": agg["Nombre_Corto"],
                "registros_15min_encontrados": agg["count_15min"],
                "medida_3_1h_asignada": f"{agg['medida_3']:.12f}",
            })

    z2_rows.sort(key=lambda x: (int(x["Hora"]), x["Nombre_Corto"], x["clave"]))
    z3_rows.sort(key=lambda x: (int(x["Hora"]), x["Nombre_Corto"], x["clave"]))
    incomplete_rows.sort(key=lambda x: (x["zona_licitacion"], int(x["Hora"]), x["Nombre_Corto"], x["clave"]))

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
        "total_rows_read_15min": total_rows_read,
        "total_rows_output_z2": len(z2_rows),
        "total_rows_output_z3": len(z3_rows),
        "total_rows_output_total": len(z2_rows) + len(z3_rows),
        "grupos_incompletos": len(incomplete_rows),
        "retiros_unicos_z2": len({row["clave"] for row in z2_rows}),
        "retiros_unicos_z3": len({row["clave"] for row in z3_rows}),
    }

    if summary_path is not None:
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "inputs": {
            "retiros_15min": str(retiros_15min_path),
            "master": "inputs/master/dvc/propietarios_objetivo_licitacion_2025_02.csv",
            "factores_dx": str(output_z2_path.parent.parent / "asignacion"),
        },
        "outputs": {
            "z2": str(output_z2_path),
            "z3": str(output_z3_path),
            "incomplete_groups": str(incomplete_groups_path) if incomplete_groups_path else None,
            "summary": str(summary_path) if summary_path else None,
        },
        "metrics": summary,
    }

    if manifest_path is not None:
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return {"summary": summary, "manifest": manifest}


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Construye retiros asignados horarios (1h) para DVC.")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--periodo", type=str, help="Periodo YYYY-MM o YYYYMM")
    g.add_argument("--yymm", type=str, help="Periodo YYMM")

    p.add_argument("--config", type=str, default=None, help="Ruta config JSON.")
    p.add_argument("--log-level", type=str, default="INFO", help="DEBUG, INFO, WARNING, ERROR")
    return p


def main() -> None:
    args = build_arg_parser().parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    periodo_input = args.yymm.strip() if args.yymm else args.periodo.strip()
    yyyymm, _ = period_ids(periodo_input)

    repo_root = find_project_root(Path(__file__).resolve().parent)
    config_path = Path(args.config).resolve() if args.config else (repo_root / "config" / "dvc_transform_retiros.json")
    cfg = load_json(config_path)

    paths_cfg = cfg.get("paths") or {}
    processed_dir = resolve_path(repo_root, paths_cfg.get("processed_dir", "data/processed"))
    inputs_master_dir = resolve_path(repo_root, paths_cfg.get("inputs_master_dir", "inputs/master"))

    input_cfg = cfg.get("input") or {}
    retiros_stage_subdir = str(input_cfg.get("retiros_stage_subdir", "retiros")).strip()
    retiros_filename = str(input_cfg.get("retiros_filename_template", "retiros_licitacion_15min__{yyyymm}.csv")).format(yyyymm=yyyymm)
    owners_master_subdir = str(input_cfg.get("owners_master_subdir", "dvc")).strip()
    owners_master_filename = str(input_cfg.get("owners_master_filename", "propietarios_objetivo_licitacion_2025_02.csv")).strip()
    delimiter = str(input_cfg.get("delimiter", ";"))
    encoding = str(input_cfg.get("encoding", "utf-8"))

    output_cfg = cfg.get("output") or {}
    domain_subdir = str(output_cfg.get("domain_subdir", "dvc")).strip()
    stage_subdir_asignacion = str(output_cfg.get("stage_subdir_asignacion", "asignacion")).strip()
    stage_subdir_retiros_asignados_1h = str(output_cfg.get("stage_subdir_retiros_asignados_1h", "retiros_asignados_1h")).strip()

    factors_filename = str(output_cfg.get("factors_filename_template", "factores_asignacion_dx__{yyyymm}.csv")).format(yyyymm=yyyymm)
    z2_filename = str(output_cfg.get("z2_filename_template", "retiros_asignados_1h__z2__{yyyymm}.csv")).format(yyyymm=yyyymm)
    z3_filename = str(output_cfg.get("z3_filename_template", "retiros_asignados_1h__z3__{yyyymm}.csv")).format(yyyymm=yyyymm)
    incomplete_filename = str(output_cfg.get("incomplete_groups_filename_template", "retiros_asignados_1h__{yyyymm}__grupos_incompletos.csv")).format(yyyymm=yyyymm)
    summary_filename = str(output_cfg.get("assigned_summary_filename_template", "retiros_asignados_1h__{yyyymm}__resumen.json")).format(yyyymm=yyyymm)
    manifest_filename = str(output_cfg.get("assigned_manifest_filename_template", "retiros_asignados_1h__{yyyymm}__manifest.json")).format(yyyymm=yyyymm)

    retiros_15min_path = (processed_dir / yyyymm / domain_subdir / retiros_stage_subdir / retiros_filename).resolve()
    master_path = (inputs_master_dir / owners_master_subdir / owners_master_filename).resolve()
    factors_path = (processed_dir / yyyymm / domain_subdir / stage_subdir_asignacion / factors_filename).resolve()

    output_dir = (processed_dir / yyyymm / domain_subdir / stage_subdir_retiros_asignados_1h).resolve()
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
    )

    LOGGER.info("Retiros asignados 1h OK")
    LOGGER.info("Resumen: %s", result["summary"])


if __name__ == "__main__":
    main()