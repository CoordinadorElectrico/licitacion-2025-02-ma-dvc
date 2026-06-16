#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple


LOGGER = logging.getLogger("dvc_extract_retiros")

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
    "Zona",
    "Nombre_Corto",
]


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
    """
    Devuelve:
      - yyyymm para carpetas  -> '202601'
      - yymm   para archivos  -> '2601'
    """
    s = period.strip()

    m = PERIOD_RE.match(s)
    if m:
        yyyy = m.group("y")
        mm = m.group("m")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    m = YYYYMM_RE.match(s)
    if m:
        yyyy = m.group("y")
        mm = m.group("m")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    m = YYMM_RE.match(s)
    if m:
        yy = m.group("yy")
        mm = m.group("mm")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"20{yy}{mm}", f"{yy}{mm}"

    raise ValueError(
        f"Formato de periodo no reconocido: '{period}'. Usa 'YYYY-MM', 'YYYYMM' o 'YYMM'."
    )


def normalize_str(value: Any) -> str:
    return str(value).strip().upper()


def load_target_owners(path: Path, delimiter: str = ";") -> Set[str]:
    if not path.exists():
        raise FileNotFoundError(f"No existe listado maestro de propietarios objetivo: {path}")

    owners: Set[str] = set()
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado de propietarios objetivo: {path}")

        normalized_fieldnames = {str(name).strip().lower(): name for name in reader.fieldnames}

        required = {"nombre_corto"}
        missing = required - set(normalized_fieldnames.keys())
        if missing:
            raise ValueError(
                f"Faltan columnas en propietarios objetivo: {sorted(missing)} | "
                f"Columnas detectadas: {reader.fieldnames}"
            )

        real_name_col = normalized_fieldnames["nombre_corto"]

        for row in reader:
            owner = normalize_str(row.get(real_name_col, ""))
            if owner:
                owners.add(owner)

    if not owners:
        raise ValueError(f"El listado maestro de propietarios objetivo está vacío: {path}")

    return owners


def write_csv(path: Path, fieldnames: List[str], rows: List[Dict[str, Any]], delimiter: str = ";") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=delimiter)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def extract_retiros_licitacion_15min(
    source_files: List[Path],
    output_dataset_path: Path,
    target_owners: Set[str],
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
    tipo_values: Set[str] | None = None,
    summary_owner_path: Path | None = None,
    summary_zone_path: Path | None = None,
    keys_path: Path | None = None,
    summary_json_path: Path | None = None,
    manifest_path: Path | None = None,
    log_every: int = 2_000_000,
) -> Dict[str, Any]:
    if not source_files:
        raise ValueError("No se informaron archivos fuente.")

    if tipo_values is None:
        tipo_values = {"R"}

    output_dataset_path.parent.mkdir(parents=True, exist_ok=True)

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
        "tipo",
    }

    total_rows_read = 0
    total_rows_extracted = 0

    unique_keys_total: Set[str] = set()
    keys_records: Set[Tuple[str, str, str]] = set()

    owner_stats: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"rows": 0, "keys": set()})
    zone_stats: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"rows": 0, "keys": set()})
    source_stats: Dict[str, Dict[str, int]] = {}

    owners_found: Set[str] = set()

    with output_dataset_path.open("w", encoding="utf-8", newline="") as f_out:
        writer = csv.DictWriter(f_out, fieldnames=OUTPUT_FIELDS, delimiter=delimiter)
        writer.writeheader()

        for source_path in source_files:
            if not source_path.exists():
                raise FileNotFoundError(f"No existe archivo fuente: {source_path}")

            LOGGER.info("Procesando fuente: %s", source_path)
            rows_read_file = 0
            rows_extracted_file = 0

            with source_path.open("r", encoding=encoding, errors="replace", newline="") as f_in:
                reader = csv.DictReader(f_in, delimiter=delimiter)
                if reader.fieldnames is None:
                    raise ValueError(f"No se pudo leer encabezado del CSV: {source_path}")

                missing = required_cols - set(reader.fieldnames)
                if missing:
                    raise ValueError(f"Faltan columnas requeridas en {source_path.name}: {sorted(missing)}")

                for row in reader:
                    total_rows_read += 1
                    rows_read_file += 1

                    if total_rows_read % log_every == 0:
                        LOGGER.info("Leídas %s filas acumuladas...", f"{total_rows_read:,}")

                    tipo = normalize_str(row.get("tipo", ""))
                    if tipo not in tipo_values:
                        continue

                    owner = normalize_str(row.get("Nombre_Corto", ""))
                    if owner not in target_owners:
                        continue

                    clave = str(row.get("clave", "")).strip()
                    zona = str(row.get("Zona", "")).strip()
                    nombre_corto_original = str(row.get("Nombre_Corto", "")).strip()

                    out_row = {
                        "nombre_barra": row.get("nombre_barra", ""),
                        "tension": row.get("tension", ""),
                        "clave": clave,
                        "Cuarto de Hora": row.get("Cuarto de Hora", ""),
                        "Fecha_Medicion": row.get("Fecha_Medicion", ""),
                        "descripcion": row.get("descripcion", ""),
                        "medida_3": row.get("medida_3", ""),
                        "Zona": zona,
                        "Nombre_Corto": nombre_corto_original,
                    }
                    writer.writerow(out_row)

                    total_rows_extracted += 1
                    rows_extracted_file += 1
                    unique_keys_total.add(clave)
                    keys_records.add((clave, nombre_corto_original, zona))
                    owners_found.add(owner)

                    owner_stats[owner]["rows"] += 1
                    owner_stats[owner]["keys"].add(clave)

                    zone_stats[zona]["rows"] += 1
                    zone_stats[zona]["keys"].add(clave)

            source_stats[source_path.name] = {
                "rows_read": rows_read_file,
                "rows_extracted": rows_extracted_file,
            }
            LOGGER.info(
                "Fuente terminada: %s | leídas=%s | extraídas=%s",
                source_path.name,
                f"{rows_read_file:,}",
                f"{rows_extracted_file:,}",
            )

    keys_rows = [
        {"clave": clave, "Nombre_Corto": nombre_corto, "Zona": zona}
        for clave, nombre_corto, zona in sorted(keys_records, key=lambda x: (x[1], x[2], x[0]))
    ]
    if keys_path is not None:
        write_csv(keys_path, ["clave", "Nombre_Corto", "Zona"], keys_rows, delimiter=delimiter)

    owner_rows = [
        {
            "Nombre_Corto": owner,
            "filas_extraidas": stats["rows"],
            "retiros_unicos": len(stats["keys"]),
        }
        for owner, stats in sorted(owner_stats.items())
    ]
    if summary_owner_path is not None:
        write_csv(
            summary_owner_path,
            ["Nombre_Corto", "filas_extraidas", "retiros_unicos"],
            owner_rows,
            delimiter=delimiter,
        )

    zone_rows = [
        {
            "Zona": zona,
            "filas_extraidas": stats["rows"],
            "retiros_unicos": len(stats["keys"]),
        }
        for zona, stats in sorted(zone_stats.items())
    ]
    if summary_zone_path is not None:
        write_csv(
            summary_zone_path,
            ["Zona", "filas_extraidas", "retiros_unicos"],
            zone_rows,
            delimiter=delimiter,
        )

    owners_not_found = sorted(target_owners - owners_found)

    summary = {
        "created_at_utc": _utc_now_iso(),
        "total_rows_read": total_rows_read,
        "total_rows_extracted": total_rows_extracted,
        "numero_retiros": len(unique_keys_total),
        "numero_retiros_por_zona": {
            zona: len(stats["keys"]) for zona, stats in sorted(zone_stats.items())
        },
        "numero_retiros_por_propietario": {
            owner: len(stats["keys"]) for owner, stats in sorted(owner_stats.items())
        },
        "listado_claves": [row["clave"] for row in keys_rows],
        "owners_not_found": owners_not_found,
        "source_files": source_stats,
    }

    if summary_json_path is not None:
        summary_json_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "filters": {
            "tipo_values": sorted(tipo_values),
            "target_owners_count": len(target_owners),
        },
        "inputs": [str(p) for p in source_files],
        "outputs": {
            "dataset": str(output_dataset_path),
            "keys": str(keys_path) if keys_path else None,
            "summary_by_owner": str(summary_owner_path) if summary_owner_path else None,
            "summary_by_zone": str(summary_zone_path) if summary_zone_path else None,
            "summary_json": str(summary_json_path) if summary_json_path else None,
        },
        "metrics": {
            "total_rows_read": total_rows_read,
            "total_rows_extracted": total_rows_extracted,
            "unique_keys_total": len(unique_keys_total),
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
    p = argparse.ArgumentParser(
        description="Extrae retiros 15min de la Licitación 2025_02 desde los balances Norte/Sur."
    )
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--periodo", type=str, help="Periodo 'YYYY-MM' o 'YYYYMM' (ej: 2026-01).")
    g.add_argument("--yymm", type=str, help="YYMM directo (ej: 2601).")

    p.add_argument(
        "--config",
        type=str,
        default=None,
        help="Ruta config JSON. Default: <repo>/config/dvc_extract_retiros.json",
    )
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

    script_path = Path(__file__).resolve()
    repo_root = find_project_root(script_path.parent)

    config_path = Path(args.config).resolve() if args.config else (repo_root / "config" / "dvc_extract_retiros.json")
    cfg = load_json(config_path)
    LOGGER.info("Config cargado: %s", config_path)

    paths_cfg = cfg.get("paths") or {}
    raw_dir = resolve_path(repo_root, paths_cfg.get("raw_dir", "data/raw"))
    processed_dir = resolve_path(repo_root, paths_cfg.get("processed_dir", "data/processed"))
    inputs_master_dir = resolve_path(repo_root, paths_cfg.get("inputs_master_dir", "inputs/master"))

    input_cfg = cfg.get("input") or {}
    balance_subdir = str(input_cfg.get("balance_subdir", "balance")).strip()
    owners_master_subdir = str(input_cfg.get("owners_master_subdir", "dvc")).strip()
    owners_filename = str(input_cfg.get("owners_filename", "propietarios_objetivo_licitacion_2025_02.csv"))
    source_files_cfg = input_cfg.get("source_files") or []
    delimiter = str(input_cfg.get("delimiter", ";"))
    encoding = str(input_cfg.get("encoding", "utf-8"))
    tipo_values = {str(x).strip().upper() for x in (input_cfg.get("tipo_values") or ["R"])}

    output_cfg = cfg.get("output") or {}
    domain_subdir = str(output_cfg.get("domain_subdir", "dvc")).strip()
    stage_subdir_retiros = str(output_cfg.get("stage_subdir_retiros", "retiros")).strip()

    dataset_name = str(output_cfg.get("dataset_name_template", "retiros_licitacion_15min__{yyyymm}.csv")).format(yyyymm=yyyymm)
    keys_name = str(output_cfg.get("keys_name_template", "retiros_licitacion_15min__{yyyymm}__claves.csv")).format(yyyymm=yyyymm)
    summary_owner_name = str(output_cfg.get("summary_owner_name_template", "retiros_licitacion_15min__{yyyymm}__resumen_por_propietario.csv")).format(yyyymm=yyyymm)
    summary_zone_name = str(output_cfg.get("summary_zone_name_template", "retiros_licitacion_15min__{yyyymm}__resumen_por_zona.csv")).format(yyyymm=yyyymm)
    summary_json_name = str(output_cfg.get("summary_json_name_template", "retiros_licitacion_15min__{yyyymm}__resumen.json")).format(yyyymm=yyyymm)
    manifest_name = str(output_cfg.get("manifest_name_template", "retiros_licitacion_15min__{yyyymm}__manifest.json")).format(yyyymm=yyyymm)

    owners_path = (inputs_master_dir / owners_master_subdir / owners_filename).resolve()
    target_owners = load_target_owners(owners_path, delimiter=delimiter)
    LOGGER.info("Propietarios objetivo cargados: %s", len(target_owners))

    source_files = [
        (raw_dir / yyyymm / balance_subdir / filename).resolve()
        for filename in source_files_cfg
    ]

    output_dir = (processed_dir / yyyymm / domain_subdir / stage_subdir_retiros).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    output_dataset_path = output_dir / dataset_name
    keys_path = output_dir / keys_name
    summary_owner_path = output_dir / summary_owner_name
    summary_zone_path = output_dir / summary_zone_name
    summary_json_path = output_dir / summary_json_name
    manifest_path = output_dir / manifest_name

    result = extract_retiros_licitacion_15min(
        source_files=source_files,
        output_dataset_path=output_dataset_path,
        target_owners=target_owners,
        delimiter=delimiter,
        encoding=encoding,
        tipo_values=tipo_values,
        summary_owner_path=summary_owner_path,
        summary_zone_path=summary_zone_path,
        keys_path=keys_path,
        summary_json_path=summary_json_path,
        manifest_path=manifest_path,
    )

    summary = result["summary"]
    LOGGER.info("Extracción OK")
    LOGGER.info("Total filas leídas: %s", f"{summary['total_rows_read']:,}")
    LOGGER.info("Total filas extraídas: %s", f"{summary['total_rows_extracted']:,}")
    LOGGER.info("Número de retiros únicos: %s", f"{summary['numero_retiros']:,}")
    if summary["owners_not_found"]:
        LOGGER.warning(
            "Propietarios objetivo sin registros en el mes: %s",
            ", ".join(summary["owners_not_found"]),
        )


if __name__ == "__main__":
    main()