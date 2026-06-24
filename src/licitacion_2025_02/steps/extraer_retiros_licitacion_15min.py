#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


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

DEFAULT_REQUIRED_COLUMNS = [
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
]

COLUMN_ALIASES: Dict[str, List[str]] = {
    "nombre_barra": ["nombre_barra", "Nombre_Barra", "barra", "Barra"],
    "tension": ["tension", "Tension", "tensión", "Tensión"],
    "clave": ["clave", "Clave", "CLAVE"],
    "Cuarto de Hora": [
        "Cuarto de Hora",
        "cuarto_hora",
        "Cuarto_Hora",
        "CuartoHora",
        "qh",
        "QH",
    ],
    "Fecha_Medicion": [
        "Fecha_Medicion",
        "fecha_medicion",
        "Fecha Medicion",
        "Fecha Medición",
        "fecha",
        "Fecha",
    ],
    "descripcion": ["descripcion", "Descripción", "descripcion_medida", "descripcion_retiro"],
    "medida_3": ["medida_3", "Medida_3", "medida3", "Medida3"],
    "Zona": ["Zona", "zona", "ZONA"],
    "Nombre_Corto": ["Nombre_Corto", "nombre_corto", "Nombre Corto", "NOMBRE_CORTO"],
    "tipo": ["tipo", "Tipo", "TIPO"],
}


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


def csv_encoding(encoding: str) -> str:
    normalized = encoding.lower().replace("_", "-")
    return "utf-8-sig" if normalized == "utf-8" else encoding


def period_ids(period: str) -> tuple[str, str]:
    """
    Devuelve:
      - yyyymm para carpetas -> '202601'
      - yymm para archivos   -> '2601'
    """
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


def normalize_key(value: Any) -> str:
    text = str(value).strip().lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text


def normalize_str(value: Any) -> str:
    return str(value).strip().upper()


def parse_int_like(value: Any) -> Optional[int]:
    text = str(value).strip().replace(",", ".")
    if text == "":
        return None

    try:
        return int(float(text))
    except ValueError:
        return None


def resolve_columns(
    fieldnames: List[str],
    required_columns: List[str],
    *,
    source_name: str,
) -> Dict[str, str]:
    """
    Mapea nombres lógicos a nombres reales del CSV.

    Permite cierta tolerancia a mayúsculas/minúsculas, tildes, espacios
    y variantes menores de encabezados.
    """
    normalized_to_real = {normalize_key(name): name for name in fieldnames}
    resolved: Dict[str, str] = {}
    missing: List[str] = []

    for logical_name in required_columns:
        aliases = COLUMN_ALIASES.get(logical_name, [logical_name])
        found_real_name: Optional[str] = None

        for alias in aliases:
            normalized_alias = normalize_key(alias)
            if normalized_alias in normalized_to_real:
                found_real_name = normalized_to_real[normalized_alias]
                break

        if found_real_name is None:
            missing.append(logical_name)
        else:
            resolved[logical_name] = found_real_name

    if missing:
        raise ValueError(
            f"Faltan columnas requeridas en {source_name}: {missing} | "
            f"Columnas detectadas: {fieldnames}"
        )

    return resolved


def get_value(row: Dict[str, Any], resolved_cols: Dict[str, str], logical_name: str) -> str:
    real_name = resolved_cols[logical_name]
    value = row.get(real_name, "")
    return "" if value is None else str(value).strip()


def load_target_owners(path: Path, delimiter: str = ";") -> Set[str]:
    if not path.exists():
        raise FileNotFoundError(f"No existe listado maestro de propietarios objetivo: {path}")

    owners: Set[str] = set()

    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as file:
        reader = csv.DictReader(file, delimiter=delimiter)

        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado de propietarios objetivo: {path}")

        resolved_cols = resolve_columns(
            list(reader.fieldnames),
            ["Nombre_Corto"],
            source_name=path.name,
        )
        owner_col = resolved_cols["Nombre_Corto"]

        for row in reader:
            owner = normalize_str(row.get(owner_col, ""))
            if owner:
                owners.add(owner)

    if not owners:
        raise ValueError(f"El listado maestro de propietarios objetivo está vacío: {path}")

    return owners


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


def extract_retiros_licitacion_15min(
    source_files: List[Path],
    output_dataset_path: Path,
    target_owners: Set[str],
    *,
    yyyymm: str,
    delimiter: str = ";",
    encoding: str = "utf-8",
    tipo_values: Optional[Set[str]] = None,
    required_columns: Optional[List[str]] = None,
    methodology: Optional[Dict[str, Any]] = None,
    validation_config: Optional[Dict[str, Any]] = None,
    summary_owner_path: Optional[Path] = None,
    summary_zone_path: Optional[Path] = None,
    keys_path: Optional[Path] = None,
    summary_json_path: Optional[Path] = None,
    manifest_path: Optional[Path] = None,
    log_every: int = 2_000_000,
) -> Dict[str, Any]:
    if not source_files:
        raise ValueError("No se informaron archivos fuente.")

    if tipo_values is None:
        tipo_values = {"R"}

    if required_columns is None:
        required_columns = DEFAULT_REQUIRED_COLUMNS

    output_dataset_path.parent.mkdir(parents=True, exist_ok=True)

    total_rows_read = 0
    total_rows_extracted = 0
    blank_key_rows = 0
    blank_energy_rows = 0

    unique_keys_total: Set[str] = set()
    keys_records: Set[Tuple[str, str, str]] = set()

    owner_stats: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"rows": 0, "keys": set()})
    zone_stats: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"rows": 0, "keys": set()})
    source_stats: Dict[str, Dict[str, Any]] = {}

    owners_found: Set[str] = set()
    quarter_counter: Counter[str] = Counter()
    source_columns: Dict[str, Dict[str, str]] = {}

    with output_dataset_path.open("w", encoding="utf-8", newline="") as file_out:
        writer = csv.DictWriter(file_out, fieldnames=OUTPUT_FIELDS, delimiter=delimiter)
        writer.writeheader()

        for source_path in source_files:
            if not source_path.exists():
                raise FileNotFoundError(f"No existe archivo fuente: {source_path}")

            LOGGER.info("Procesando fuente: %s", source_path)

            rows_read_file = 0
            rows_extracted_file = 0
            rows_filtered_tipo = 0
            rows_filtered_owner = 0

            with source_path.open("r", encoding=csv_encoding(encoding), errors="replace", newline="") as file_in:
                reader = csv.DictReader(file_in, delimiter=delimiter)

                if reader.fieldnames is None:
                    raise ValueError(f"No se pudo leer encabezado del CSV: {source_path}")

                resolved_cols = resolve_columns(
                    list(reader.fieldnames),
                    required_columns,
                    source_name=source_path.name,
                )
                source_columns[source_path.name] = resolved_cols

                for row in reader:
                    total_rows_read += 1
                    rows_read_file += 1

                    if log_every > 0 and total_rows_read % log_every == 0:
                        LOGGER.info("Leídas %s filas acumuladas...", f"{total_rows_read:,}")

                    tipo = normalize_str(get_value(row, resolved_cols, "tipo"))
                    if tipo not in tipo_values:
                        rows_filtered_tipo += 1
                        continue

                    owner = normalize_str(get_value(row, resolved_cols, "Nombre_Corto"))
                    if owner not in target_owners:
                        rows_filtered_owner += 1
                        continue

                    clave = get_value(row, resolved_cols, "clave")
                    zona = get_value(row, resolved_cols, "Zona")
                    nombre_corto_original = get_value(row, resolved_cols, "Nombre_Corto")
                    cuarto_hora = get_value(row, resolved_cols, "Cuarto de Hora")
                    medida_3 = get_value(row, resolved_cols, "medida_3")

                    if not clave:
                        blank_key_rows += 1

                    if medida_3 == "":
                        blank_energy_rows += 1

                    qh_int = parse_int_like(cuarto_hora)
                    if qh_int is not None:
                        quarter_counter[str(qh_int)] += 1
                    else:
                        quarter_counter["sin_cuarto_hora"] += 1

                    out_row = {
                        "nombre_barra": get_value(row, resolved_cols, "nombre_barra"),
                        "tension": get_value(row, resolved_cols, "tension"),
                        "clave": clave,
                        "Cuarto de Hora": cuarto_hora,
                        "Fecha_Medicion": get_value(row, resolved_cols, "Fecha_Medicion"),
                        "descripcion": get_value(row, resolved_cols, "descripcion"),
                        "medida_3": medida_3,
                        "Zona": zona,
                        "Nombre_Corto": nombre_corto_original,
                    }
                    writer.writerow(out_row)

                    total_rows_extracted += 1
                    rows_extracted_file += 1

                    if clave:
                        unique_keys_total.add(clave)
                        keys_records.add((clave, nombre_corto_original, zona))

                    owners_found.add(owner)

                    owner_stats[owner]["rows"] += 1
                    if clave:
                        owner_stats[owner]["keys"].add(clave)

                    zone_stats[zona]["rows"] += 1
                    if clave:
                        zone_stats[zona]["keys"].add(clave)

            source_stats[source_path.name] = {
                "path": str(source_path),
                "rows_read": rows_read_file,
                "rows_extracted": rows_extracted_file,
                "rows_filtered_by_tipo": rows_filtered_tipo,
                "rows_filtered_by_owner": rows_filtered_owner,
            }

            LOGGER.info(
                "Fuente terminada: %s | leídas=%s | extraídas=%s",
                source_path.name,
                f"{rows_read_file:,}",
                f"{rows_extracted_file:,}",
            )

    keys_rows = [
        {
            "clave": clave,
            "Nombre_Corto": nombre_corto,
            "Zona": zona,
        }
        for clave, nombre_corto, zona in sorted(keys_records, key=lambda item: (item[1], item[2], item[0]))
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

    methodology_payload = methodology or {}
    validation_payload = validation_config or {}

    summary = {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "methodology": {
            "source_granularity": methodology_payload.get("source_granularity", "15min"),
            "productive_output_granularity": methodology_payload.get("productive_output_granularity", "15min"),
            "role": methodology_payload.get("role", "extraccion_fuente_dvc"),
            "is_legacy": methodology_payload.get("is_legacy", False),
            "aggregation": "none",
        },
        "schema": {
            "output_fields": OUTPUT_FIELDS,
            "required_source_columns": required_columns,
        },
        "metrics": {
            "total_rows_read": total_rows_read,
            "total_rows_extracted": total_rows_extracted,
            "numero_retiros": len(unique_keys_total),
            "blank_key_rows": blank_key_rows,
            "blank_energy_rows": blank_energy_rows,
            "quarter_hour_distribution": dict(sorted(quarter_counter.items())),
        },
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
        "yyyymm": yyyymm,
        "methodology": {
            "source_granularity": methodology_payload.get("source_granularity", "15min"),
            "productive_output_granularity": methodology_payload.get("productive_output_granularity", "15min"),
            "role": methodology_payload.get("role", "extraccion_fuente_dvc"),
            "is_legacy": methodology_payload.get("is_legacy", False),
            "aggregation": "none",
            "note": (
                "Este paso extrae retiros en granularidad 15min. "
                "No agrega energía a hora y conserva Cuarto de Hora, Fecha_Medicion, clave, "
                "barra, tensión, Zona y Nombre_Corto."
            ),
        },
        "validation": {
            "expected_source_granularity": validation_payload.get("expected_source_granularity", "15min"),
            "expected_output_granularity": validation_payload.get("expected_output_granularity", "15min"),
            "expected_intervals_per_hour": validation_payload.get("expected_intervals_per_hour", 4),
            "required_columns": required_columns,
            "output_fields": OUTPUT_FIELDS,
        },
        "filters": {
            "tipo_values": sorted(tipo_values),
            "target_owners_count": len(target_owners),
        },
        "inputs": {
            "source_files": [str(path) for path in source_files],
            "source_columns_resolved": source_columns,
        },
        "outputs": {
            "dataset": str(output_dataset_path),
            "keys": str(keys_path) if keys_path else None,
            "summary_by_owner": str(summary_owner_path) if summary_owner_path else None,
            "summary_by_zone": str(summary_zone_path) if summary_zone_path else None,
            "summary_json": str(summary_json_path) if summary_json_path else None,
            "manifest": str(manifest_path) if manifest_path else None,
        },
        "metrics": {
            "total_rows_read": total_rows_read,
            "total_rows_extracted": total_rows_extracted,
            "unique_keys_total": len(unique_keys_total),
            "blank_key_rows": blank_key_rows,
            "blank_energy_rows": blank_energy_rows,
            "quarter_hour_distribution": dict(sorted(quarter_counter.items())),
        },
        "source_files": source_stats,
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
            "Extrae retiros regulados 15min asociados a la Licitación 2025/02 "
            "desde balances valorizados Norte/Sur."
        )
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--periodo", type=str, help="Periodo 'YYYY-MM' o 'YYYYMM' (ej: 2026-02).")
    group.add_argument("--yymm", type=str, help="YYMM directo (ej: 2602).")

    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Ruta config JSON. Default: <repo>/config/dvc_extract_retiros.json",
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

    script_path = Path(__file__).resolve()
    repo_root = find_project_root(script_path.parent)

    config_path = (
        Path(args.config).resolve()
        if args.config
        else (repo_root / "config" / "dvc_extract_retiros.json").resolve()
    )

    cfg = load_json(config_path)
    LOGGER.info("Config cargado: %s", config_path)

    methodology_cfg = cfg.get("methodology") or {}
    validation_cfg = cfg.get("validation") or {}

    paths_cfg = cfg.get("paths") or {}
    raw_dir = resolve_path(repo_root, str(paths_cfg.get("raw_dir", "data/raw")))
    processed_dir = resolve_path(repo_root, str(paths_cfg.get("processed_dir", "data/processed")))
    inputs_master_dir = resolve_path(repo_root, str(paths_cfg.get("inputs_master_dir", "inputs/master")))

    input_cfg = cfg.get("input") or {}
    balance_subdir = str(input_cfg.get("balance_subdir", "balance")).strip()
    owners_master_subdir = str(input_cfg.get("owners_master_subdir", "dvc")).strip()
    owners_filename = str(input_cfg.get("owners_filename", "propietarios_objetivo_licitacion_2025_02.csv"))
    source_files_cfg = input_cfg.get("source_files") or []
    delimiter = str(input_cfg.get("delimiter", ";"))
    encoding = str(input_cfg.get("encoding", "utf-8"))
    tipo_values = {str(value).strip().upper() for value in (input_cfg.get("tipo_values") or ["R"])}

    if not isinstance(source_files_cfg, list) or not source_files_cfg:
        raise ValueError("La configuración input.source_files debe ser una lista no vacía.")

    required_columns = validation_cfg.get("required_columns") or DEFAULT_REQUIRED_COLUMNS
    required_columns = [str(column) for column in required_columns]

    output_cfg = cfg.get("output") or {}
    domain_subdir = str(output_cfg.get("domain_subdir", "dvc")).strip()
    stage_subdir_retiros = str(output_cfg.get("stage_subdir_retiros", "retiros")).strip()

    dataset_name = str(
        output_cfg.get("dataset_name_template", "retiros_licitacion_15min__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    keys_name = str(
        output_cfg.get("keys_name_template", "retiros_licitacion_15min__{yyyymm}__claves.csv")
    ).format(yyyymm=yyyymm)
    summary_owner_name = str(
        output_cfg.get(
            "summary_owner_name_template",
            "retiros_licitacion_15min__{yyyymm}__resumen_por_propietario.csv",
        )
    ).format(yyyymm=yyyymm)
    summary_zone_name = str(
        output_cfg.get(
            "summary_zone_name_template",
            "retiros_licitacion_15min__{yyyymm}__resumen_por_zona.csv",
        )
    ).format(yyyymm=yyyymm)
    summary_json_name = str(
        output_cfg.get("summary_json_name_template", "retiros_licitacion_15min__{yyyymm}__resumen.json")
    ).format(yyyymm=yyyymm)
    manifest_name = str(
        output_cfg.get("manifest_name_template", "retiros_licitacion_15min__{yyyymm}__manifest.json")
    ).format(yyyymm=yyyymm)

    owners_path = (inputs_master_dir / owners_master_subdir / owners_filename).resolve()
    target_owners = load_target_owners(owners_path, delimiter=delimiter)
    LOGGER.info("Propietarios objetivo cargados: %s", len(target_owners))

    source_files = [
        (raw_dir / yyyymm / balance_subdir / str(filename)).resolve()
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
        yyyymm=yyyymm,
        delimiter=delimiter,
        encoding=encoding,
        tipo_values=tipo_values,
        required_columns=required_columns,
        methodology=methodology_cfg,
        validation_config=validation_cfg,
        summary_owner_path=summary_owner_path,
        summary_zone_path=summary_zone_path,
        keys_path=keys_path,
        summary_json_path=summary_json_path,
        manifest_path=manifest_path,
    )

    summary = result["summary"]
    metrics = summary["metrics"]

    LOGGER.info("Extracción OK")
    LOGGER.info("Total filas leídas: %s", f"{metrics['total_rows_read']:,}")
    LOGGER.info("Total filas extraídas: %s", f"{metrics['total_rows_extracted']:,}")
    LOGGER.info("Número de retiros únicos: %s", f"{summary['metrics']['numero_retiros']:,}")
    LOGGER.info("Distribución por cuarto de hora: %s", metrics["quarter_hour_distribution"])

    if summary["owners_not_found"]:
        LOGGER.warning(
            "Propietarios objetivo sin registros en el mes: %s",
            ", ".join(summary["owners_not_found"]),
        )

    LOGGER.info("Dataset: %s", output_dataset_path)
    LOGGER.info("Manifest: %s", manifest_path)


if __name__ == "__main__":
    main()