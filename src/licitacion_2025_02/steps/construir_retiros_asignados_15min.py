#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


LOGGER = logging.getLogger("dvc_build_15min")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")

OUTPUT_FIELDS = [
    "nombre_barra",
    "tension",
    "clave",
    "Cuarto de Hora",
    "Fecha_Medicion",
    "descripcion",
    "medida_3",
    "medida_3_original",
    "factor_licitacion_2025_02",
    "zona_licitacion",
    "metodo_asignacion",
    "Zona",
    "Nombre_Corto",
]

DIAGNOSTIC_FIELDS = [
    "motivo",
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
        raise ValueError(f"El JSON debe tener un objeto raíz: {path}")

    return data


def resolve_path(root: Path, maybe_rel: str) -> Path:
    path = Path(maybe_rel)
    return (root / path).resolve() if not path.is_absolute() else path.resolve()


def csv_encoding(encoding: str) -> str:
    normalized = encoding.lower().replace("_", "-")
    return "utf-8-sig" if normalized == "utf-8" else encoding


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


def normalize(value: Any) -> str:
    return str(value).strip().upper()


def parse_float(value: Any) -> float:
    text = str(value).strip().replace(",", ".")
    if text == "":
        return 0.0
    return float(text)


def parse_optional_int(value: Any) -> Optional[int]:
    text = str(value).strip().replace(",", ".")
    if text == "":
        return None

    try:
        return int(float(text))
    except ValueError:
        return None


def require_columns(fieldnames: List[str], required: set[str], *, source_name: str) -> None:
    missing = required - set(fieldnames)
    if missing:
        raise ValueError(
            f"Faltan columnas requeridas en {source_name}: {sorted(missing)} | "
            f"Columnas detectadas: {fieldnames}"
        )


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
            key = normalize(row.get("nombre_corto", ""))
            if not key:
                continue

            zona = str(row.get("zona_licitacion", "")).strip().upper()
            metodo = str(row.get("metodo_asignacion", "")).strip()

            if zona not in {"Z2", "Z3"}:
                raise ValueError(
                    f"Zona de licitación no reconocida en maestro para {row.get('nombre_corto')}: {zona}"
                )

            data[key] = {
                "nombre_corto": str(row.get("nombre_corto", "")).strip(),
                "zona_licitacion": zona,
                "metodo_asignacion": metodo,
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
            raise ValueError(f"No se pudo leer encabezado de factores DX: {path}")

        required = {"nombre_corto", "factor_licitacion_2025_02"}
        require_columns(list(reader.fieldnames), required, source_name=path.name)

        data: Dict[str, float] = {}

        for row in reader:
            key = normalize(row.get("nombre_corto", ""))
            if not key:
                continue

            factor = parse_float(row.get("factor_licitacion_2025_02", ""))
            data[key] = factor

    if not data:
        raise ValueError(f"El archivo de factores DX no contiene registros válidos: {path}")

    return data


def build_output_row(
    *,
    source_row: Dict[str, Any],
    factor: float,
    zona_licitacion: str,
    metodo_asignacion: str,
) -> Dict[str, Any]:
    energia_original = parse_float(source_row.get("medida_3", ""))
    energia_asignada = energia_original * factor

    return {
        "nombre_barra": str(source_row.get("nombre_barra", "")).strip(),
        "tension": str(source_row.get("tension", "")).strip(),
        "clave": str(source_row.get("clave", "")).strip(),
        "Cuarto de Hora": str(source_row.get("Cuarto de Hora", "")).strip(),
        "Fecha_Medicion": str(source_row.get("Fecha_Medicion", "")).strip(),
        "descripcion": str(source_row.get("descripcion", "")).strip(),
        "medida_3": f"{energia_asignada:.12f}",
        "medida_3_original": f"{energia_original:.12f}",
        "factor_licitacion_2025_02": f"{factor:.12f}",
        "zona_licitacion": zona_licitacion,
        "metodo_asignacion": metodo_asignacion,
        "Zona": str(source_row.get("Zona", "")).strip(),
        "Nombre_Corto": str(source_row.get("Nombre_Corto", "")).strip(),
    }


def diagnostic_row(source_row: Dict[str, Any], motivo: str) -> Dict[str, Any]:
    return {
        "motivo": motivo,
        "nombre_barra": str(source_row.get("nombre_barra", "")).strip(),
        "tension": str(source_row.get("tension", "")).strip(),
        "clave": str(source_row.get("clave", "")).strip(),
        "Cuarto de Hora": str(source_row.get("Cuarto de Hora", "")).strip(),
        "Fecha_Medicion": str(source_row.get("Fecha_Medicion", "")).strip(),
        "descripcion": str(source_row.get("descripcion", "")).strip(),
        "medida_3": str(source_row.get("medida_3", "")).strip(),
        "Zona": str(source_row.get("Zona", "")).strip(),
        "Nombre_Corto": str(source_row.get("Nombre_Corto", "")).strip(),
    }


def construir_retiros_asignados_15min(
    *,
    retiros_15min_path: Path,
    master_map: Dict[str, Dict[str, str]],
    factors_map: Dict[str, float],
    output_z2_path: Path,
    output_z3_path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
    diagnostic_path: Optional[Path] = None,
    summary_path: Optional[Path] = None,
    manifest_path: Optional[Path] = None,
    config_path: Optional[Path] = None,
    master_path: Optional[Path] = None,
    factors_path: Optional[Path] = None,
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

    total_rows_read = 0
    total_rows_output_z2 = 0
    total_rows_output_z3 = 0

    total_energy_original = 0.0
    total_energy_assigned_z2 = 0.0
    total_energy_assigned_z3 = 0.0

    z2_rows: List[Dict[str, Any]] = []
    z3_rows: List[Dict[str, Any]] = []
    diagnostic_rows: List[Dict[str, Any]] = []

    owner_stats: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {
            "rows": 0,
            "keys": set(),
            "energy_original": 0.0,
            "energy_assigned": 0.0,
        }
    )
    zone_stats: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {
            "rows": 0,
            "keys": set(),
            "energy_original": 0.0,
            "energy_assigned": 0.0,
        }
    )

    quarter_counter: Counter[str] = Counter()
    factor_counter: Counter[str] = Counter()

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

            nombre_corto_original = str(row.get("Nombre_Corto", "")).strip()
            nombre_corto_norm = normalize(nombre_corto_original)
            clave = str(row.get("clave", "")).strip()

            if not nombre_corto_norm:
                diagnostic_rows.append(diagnostic_row(row, "nombre_corto_vacio"))
                continue

            if nombre_corto_norm not in master_map:
                diagnostic_rows.append(diagnostic_row(row, "nombre_corto_no_existe_en_maestro"))
                continue

            if nombre_corto_norm not in factors_map:
                diagnostic_rows.append(diagnostic_row(row, "nombre_corto_no_existe_en_factores_dx"))
                continue

            meta = master_map[nombre_corto_norm]
            zona_licitacion = str(meta["zona_licitacion"]).strip().upper()
            metodo_asignacion = str(meta["metodo_asignacion"]).strip()
            factor = float(factors_map[nombre_corto_norm])

            if zona_licitacion not in {"Z2", "Z3"}:
                diagnostic_rows.append(diagnostic_row(row, f"zona_licitacion_no_reconocida_{zona_licitacion}"))
                continue

            try:
                energia_original = parse_float(row.get("medida_3", ""))
            except ValueError:
                diagnostic_rows.append(diagnostic_row(row, "medida_3_no_numerica"))
                continue

            energia_asignada = energia_original * factor
            out_row = build_output_row(
                source_row=row,
                factor=factor,
                zona_licitacion=zona_licitacion,
                metodo_asignacion=metodo_asignacion,
            )

            qh = parse_optional_int(row.get("Cuarto de Hora", ""))
            quarter_counter[str(qh) if qh is not None else "sin_cuarto_hora"] += 1
            factor_counter[f"{factor:.12f}"] += 1

            owner_stats[nombre_corto_original]["rows"] += 1
            owner_stats[nombre_corto_original]["energy_original"] += energia_original
            owner_stats[nombre_corto_original]["energy_assigned"] += energia_asignada
            if clave:
                owner_stats[nombre_corto_original]["keys"].add(clave)

            zone_stats[zona_licitacion]["rows"] += 1
            zone_stats[zona_licitacion]["energy_original"] += energia_original
            zone_stats[zona_licitacion]["energy_assigned"] += energia_asignada
            if clave:
                zone_stats[zona_licitacion]["keys"].add(clave)

            total_energy_original += energia_original

            if zona_licitacion == "Z2":
                z2_rows.append(out_row)
                total_rows_output_z2 += 1
                total_energy_assigned_z2 += energia_asignada
            elif zona_licitacion == "Z3":
                z3_rows.append(out_row)
                total_rows_output_z3 += 1
                total_energy_assigned_z3 += energia_asignada

    z2_rows.sort(
        key=lambda item: (
            str(item["Fecha_Medicion"]),
            parse_optional_int(item["Cuarto de Hora"]) or 0,
            str(item["Nombre_Corto"]),
            str(item["clave"]),
            str(item["nombre_barra"]),
            str(item["tension"]),
        )
    )
    z3_rows.sort(
        key=lambda item: (
            str(item["Fecha_Medicion"]),
            parse_optional_int(item["Cuarto de Hora"]) or 0,
            str(item["Nombre_Corto"]),
            str(item["clave"]),
            str(item["nombre_barra"]),
            str(item["tension"]),
        )
    )

    write_csv(output_z2_path, OUTPUT_FIELDS, z2_rows, delimiter=delimiter)
    write_csv(output_z3_path, OUTPUT_FIELDS, z3_rows, delimiter=delimiter)

    if diagnostic_path is not None:
        write_csv(diagnostic_path, DIAGNOSTIC_FIELDS, diagnostic_rows, delimiter=delimiter)

    summary_owner = {
        owner: {
            "rows": stats["rows"],
            "retiros_unicos": len(stats["keys"]),
            "energy_original": stats["energy_original"],
            "energy_assigned": stats["energy_assigned"],
        }
        for owner, stats in sorted(owner_stats.items())
    }

    summary_zone = {
        zone: {
            "rows": stats["rows"],
            "retiros_unicos": len(stats["keys"]),
            "energy_original": stats["energy_original"],
            "energy_assigned": stats["energy_assigned"],
        }
        for zone, stats in sorted(zone_stats.items())
    }

    summary = {
        "created_at_utc": _utc_now_iso(),
        "methodology": {
            "status": "productive",
            "script_role": "retiros_asignados_quinceminutales",
            "source_granularity": "15min",
            "output_granularity": "15min",
            "aggregation": "none",
            "productive_for_v0_2_0": True,
            "assignment_rule": "medida_3_asignada_15min = medida_3_original_15min * factor_licitacion_2025_02",
        },
        "metrics": {
            "total_rows_read_15min": total_rows_read,
            "total_rows_output_z2": total_rows_output_z2,
            "total_rows_output_z3": total_rows_output_z3,
            "total_rows_output_total": total_rows_output_z2 + total_rows_output_z3,
            "diagnostic_rows": len(diagnostic_rows),
            "total_energy_original": total_energy_original,
            "total_energy_assigned_z2": total_energy_assigned_z2,
            "total_energy_assigned_z3": total_energy_assigned_z3,
            "total_energy_assigned": total_energy_assigned_z2 + total_energy_assigned_z3,
            "quarter_hour_distribution": dict(sorted(quarter_counter.items())),
            "factor_distribution": dict(sorted(factor_counter.items())),
        },
        "by_zone": summary_zone,
        "by_owner": summary_owner,
    }

    if summary_path is not None:
        summary_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "methodology": {
            "status": "productive",
            "script_role": "retiros_asignados_quinceminutales",
            "source_granularity": "15min",
            "output_granularity": "15min",
            "aggregation": "none",
            "productive_for_v0_2_0": True,
            "note": (
                "Este paso aplica factores de asignación DX por intervalo 15min. "
                "No agrega energía a hora. Conserva Cuarto de Hora, Fecha_Medicion, clave, "
                "barra, tensión, Zona y Nombre_Corto."
            ),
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
            "diagnostic": str(diagnostic_path) if diagnostic_path else None,
            "summary": str(summary_path) if summary_path else None,
            "manifest": str(manifest_path) if manifest_path else None,
        },
        "schema": {
            "output_fields": OUTPUT_FIELDS,
            "diagnostic_fields": DIAGNOSTIC_FIELDS,
        },
        "metrics": summary["metrics"],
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
            "Construye retiros asignados con granularidad 15min para DVC. "
            "Flujo productivo v0.2.0."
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
    stage_subdir_retiros_asignados_15min = str(
        output_cfg.get("stage_subdir_retiros_asignados_15min", "retiros_asignados_15min")
    ).strip()

    factors_filename = str(
        output_cfg.get("factors_filename_template", "factores_asignacion_dx__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    z2_filename = str(
        output_cfg.get("z2_15min_filename_template", "retiros_asignados_15min__z2__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    z3_filename = str(
        output_cfg.get("z3_15min_filename_template", "retiros_asignados_15min__z3__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    diagnostic_filename = str(
        output_cfg.get(
            "incomplete_groups_15min_filename_template",
            "retiros_asignados_15min__{yyyymm}__diagnostico.csv",
        )
    ).format(yyyymm=yyyymm)
    summary_filename = str(
        output_cfg.get(
            "assigned_15min_summary_filename_template",
            "retiros_asignados_15min__{yyyymm}__resumen.json",
        )
    ).format(yyyymm=yyyymm)
    manifest_filename = str(
        output_cfg.get(
            "assigned_15min_manifest_filename_template",
            "retiros_asignados_15min__{yyyymm}__manifest.json",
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
        processed_dir / yyyymm / domain_subdir / stage_subdir_retiros_asignados_15min
    ).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    output_z2_path = output_dir / z2_filename
    output_z3_path = output_dir / z3_filename
    diagnostic_path = output_dir / diagnostic_filename
    summary_path = output_dir / summary_filename
    manifest_path = output_dir / manifest_filename

    master_map = load_master(master_path, delimiter=delimiter)
    factors_map = load_factors(factors_path, delimiter=delimiter)

    result = construir_retiros_asignados_15min(
        retiros_15min_path=retiros_15min_path,
        master_map=master_map,
        factors_map=factors_map,
        output_z2_path=output_z2_path,
        output_z3_path=output_z3_path,
        delimiter=delimiter,
        encoding=encoding,
        diagnostic_path=diagnostic_path,
        summary_path=summary_path,
        manifest_path=manifest_path,
        config_path=config_path,
        master_path=master_path,
        factors_path=factors_path,
    )

    metrics = result["summary"]["metrics"]

    LOGGER.info("Retiros asignados 15min OK")
    LOGGER.info("Filas leídas 15min: %s", f"{metrics['total_rows_read_15min']:,}")
    LOGGER.info("Filas salida Z2: %s", f"{metrics['total_rows_output_z2']:,}")
    LOGGER.info("Filas salida Z3: %s", f"{metrics['total_rows_output_z3']:,}")
    LOGGER.info("Filas diagnóstico: %s", f"{metrics['diagnostic_rows']:,}")
    LOGGER.info("Salida Z2: %s", output_z2_path)
    LOGGER.info("Salida Z3: %s", output_z3_path)
    LOGGER.info("Resumen: %s", summary_path)
    LOGGER.info("Manifest: %s", manifest_path)


if __name__ == "__main__":
    main()