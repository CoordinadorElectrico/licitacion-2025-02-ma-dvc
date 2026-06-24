#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


LOGGER = logging.getLogger("dvc_factors_dx")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")

OUTPUT_FIELDS = [
    "nombre_corto",
    "zona_licitacion",
    "metodo_asignacion",
    "energia_total_kwh_dx",
    "energia_licitacion_2025_02_kwh",
    "factor_licitacion_2025_02",
    "estado",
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
        raise ValueError(f"El JSON debe ser un objeto raíz: {path}")

    return data


def resolve_path(root: Path, maybe_rel: str) -> Path:
    path = Path(maybe_rel)
    return (root / path).resolve() if not path.is_absolute() else path.resolve()


def period_ids(period: str) -> tuple[str, str]:
    """
    Devuelve:
      - yyyymm para carpetas -> '202602'
      - yymm para archivos   -> '2602'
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


def normalize_header(value: Any) -> str:
    """
    Normaliza encabezados de CSV:
    - elimina BOM;
    - elimina acentos;
    - pasa a minúscula;
    - reemplaza separadores por underscore.
    """
    text = str(value).replace("\ufeff", "").strip()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text


def normalize_code(value: Any) -> str:
    """
    Normaliza códigos y métodos para comparación robusta.

    Ejemplos:
      'Asignación DX' -> 'ASIGNACION_DX'
      'ENEL GENERACION' -> 'ENEL_GENERACION'
    """
    text = str(value).strip()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.upper()
    text = re.sub(r"[^A-Z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text


def normalize_owner(value: Any) -> str:
    return str(value).strip().upper()


def csv_encoding(encoding: str) -> str:
    normalized = encoding.lower().replace("_", "-")
    return "utf-8-sig" if normalized == "utf-8" else encoding


def open_text_file(path: Path, encoding: str):
    if not path.exists():
        raise FileNotFoundError(f"No existe archivo: {path}")

    return path.open(
        "r",
        encoding=csv_encoding(encoding),
        errors="replace",
        newline="",
    )


def parse_float(value: Any) -> float:
    """
    Convierte números provenientes de CSV.

    Soporta:
      - 1234.56
      - 1234,56
      - 1.234,56
      - 1,234.56
      - vacío -> 0.0
    """
    if value is None:
        return 0.0

    text = str(value).strip()
    if text == "":
        return 0.0

    text = text.replace(" ", "")

    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")

    return float(text)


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


def require_columns(
    fieldnames: List[str],
    required_normalized: set[str],
    *,
    source_name: str,
) -> Dict[str, str]:
    normalized_fieldnames = {normalize_header(name): name for name in fieldnames}
    missing = required_normalized - set(normalized_fieldnames)

    if missing:
        raise ValueError(
            f"Faltan columnas requeridas en {source_name}: {sorted(missing)} | "
            f"encabezados detectados={fieldnames}"
        )

    return normalized_fieldnames


def load_master(path: Path, delimiter: str = ";") -> List[Dict[str, str]]:
    with open_text_file(path, "utf-8") as file:
        reader = csv.DictReader(file, delimiter=delimiter)

        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado del maestro: {path}")

        normalized_fieldnames = require_columns(
            list(reader.fieldnames),
            {"nombre_corto", "zona_licitacion", "metodo_asignacion"},
            source_name=path.name,
        )

        rows: List[Dict[str, str]] = []
        owners_seen: set[str] = set()

        for row in reader:
            nombre_corto = str(row.get(normalized_fieldnames["nombre_corto"], "")).strip()
            if not nombre_corto:
                continue

            owner_key = normalize_owner(nombre_corto)
            if owner_key in owners_seen:
                raise ValueError(f"Propietario duplicado en maestro: {nombre_corto}")

            owners_seen.add(owner_key)

            zona = str(row.get(normalized_fieldnames["zona_licitacion"], "")).strip().upper()
            metodo = normalize_code(row.get(normalized_fieldnames["metodo_asignacion"], ""))

            if zona not in {"Z2", "Z3"}:
                raise ValueError(f"Zona de licitación no reconocida para {nombre_corto}: {zona}")

            if metodo not in {"DIRECTO", "ASIGNACION_DX"}:
                raise ValueError(f"Método de asignación no reconocido para {nombre_corto}: {metodo}")

            rows.append(
                {
                    "nombre_corto": nombre_corto,
                    "zona_licitacion": zona,
                    "metodo_asignacion": metodo,
                }
            )

        if not rows:
            raise ValueError(f"El maestro no contiene propietarios válidos: {path}")

        return rows


def calcular_factores_dx(
    master_rows: List[Dict[str, str]],
    asignacion_dx_path: Path,
    output_factors_path: Path,
    *,
    yyyymm: str,
    yymm: str,
    delimiter: str = ";",
    encoding: str = "utf-8",
    suministrador_objetivo: str = "ENEL_GENERACION",
    codigo_cne_prefix: str = "2025/02",
    summary_path: Optional[Path] = None,
    manifest_path: Optional[Path] = None,
    config_path: Optional[Path] = None,
    master_path: Optional[Path] = None,
    methodology: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if not asignacion_dx_path.exists():
        raise FileNotFoundError(f"No existe archivo Asignacion DX: {asignacion_dx_path}")

    suministrador_objetivo_norm = normalize_code(suministrador_objetivo)

    denominador: Dict[str, float] = {}
    numerador: Dict[str, float] = {}
    raw_grupbalance_by_norm: Dict[str, str] = {}

    rows_read_asignacion_dx = 0
    rows_without_grupbalance = 0
    rows_matching_contract = 0

    with open_text_file(asignacion_dx_path, encoding) as file:
        reader = csv.DictReader(file, delimiter=delimiter)

        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado de Asignacion DX: {asignacion_dx_path}")

        normalized_fieldnames = require_columns(
            list(reader.fieldnames),
            {"grupbalance", "suministrador", "codigo_cne", "energia_kwh"},
            source_name=asignacion_dx_path.name,
        )

        col_grupbalance = normalized_fieldnames["grupbalance"]
        col_suministrador = normalized_fieldnames["suministrador"]
        col_codigo_cne = normalized_fieldnames["codigo_cne"]
        col_energia_kwh = normalized_fieldnames["energia_kwh"]

        for row in reader:
            rows_read_asignacion_dx += 1

            grupbalance_raw = str(row.get(col_grupbalance, "")).strip()
            if not grupbalance_raw:
                rows_without_grupbalance += 1
                continue

            grupbalance_key = normalize_owner(grupbalance_raw)
            raw_grupbalance_by_norm.setdefault(grupbalance_key, grupbalance_raw)

            energia = parse_float(row.get(col_energia_kwh, "0"))
            denominador[grupbalance_key] = denominador.get(grupbalance_key, 0.0) + energia

            suministrador = normalize_code(row.get(col_suministrador, ""))
            codigo_cne = str(row.get(col_codigo_cne, "")).strip()

            if suministrador == suministrador_objetivo_norm and codigo_cne.startswith(codigo_cne_prefix):
                numerador[grupbalance_key] = numerador.get(grupbalance_key, 0.0) + energia
                rows_matching_contract += 1

    rows_out: List[Dict[str, Any]] = []
    directos = 0
    asignacion_dx = 0
    sin_denominador: List[str] = []
    state_counter: Counter[str] = Counter()
    method_counter: Counter[str] = Counter()
    factor_values: List[float] = []

    for row in master_rows:
        nombre_corto = str(row["nombre_corto"]).strip()
        nombre_corto_key = normalize_owner(nombre_corto)
        zona = str(row["zona_licitacion"]).strip().upper()
        metodo = normalize_code(row["metodo_asignacion"])

        method_counter[metodo] += 1

        if metodo == "DIRECTO":
            factor = 1.0
            energia_total: Any = ""
            energia_licitacion: Any = ""
            estado = "DIRECTO_100"
            directos += 1

        elif metodo == "ASIGNACION_DX":
            total = denominador.get(nombre_corto_key, 0.0)
            licitacion = numerador.get(nombre_corto_key, 0.0)

            if total <= 0:
                factor = 0.0
                estado = "SIN_DENOMINADOR"
                sin_denominador.append(nombre_corto)
            else:
                factor = licitacion / total
                estado = "OK"

            energia_total = f"{total:.12f}"
            energia_licitacion = f"{licitacion:.12f}"
            asignacion_dx += 1

        else:
            raise ValueError(f"Método de asignación no reconocido: {metodo}")

        factor_values.append(factor)
        state_counter[estado] += 1

        rows_out.append(
            {
                "nombre_corto": nombre_corto,
                "zona_licitacion": zona,
                "metodo_asignacion": metodo,
                "energia_total_kwh_dx": energia_total,
                "energia_licitacion_2025_02_kwh": energia_licitacion,
                "factor_licitacion_2025_02": f"{factor:.12f}",
                "estado": estado,
            }
        )

    rows_out.sort(key=lambda item: (item["zona_licitacion"], item["nombre_corto"]))

    write_csv(
        output_factors_path,
        OUTPUT_FIELDS,
        rows_out,
        delimiter=delimiter,
    )

    methodology_payload = methodology or {}

    summary = {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "yymm": yymm,
        "methodology": {
            "status": "productive_parameter",
            "script_role": "calculo_factores_asignacion_dx",
            "granularity": "mensual",
            "applies_to": [
                "retiros_asignados_15min",
                "retiros_asignados_1h_legacy",
            ],
            "source_granularity_downstream": methodology_payload.get("source_granularity", "15min"),
            "productive_output_granularity_downstream": methodology_payload.get(
                "productive_output_granularity",
                "15min",
            ),
            "note": (
                "Los factores DX son parámetros mensuales. No cambian por la refactorización "
                "a granularidad quinceminutal; se aplican sobre cada intervalo 15min en el "
                "flujo productivo nuevo."
            ),
        },
        "archivo_asignacion_dx": str(asignacion_dx_path),
        "propietarios_total": len(rows_out),
        "propietarios_directos": directos,
        "propietarios_asignacion_dx": asignacion_dx,
        "estado_conteo": dict(sorted(state_counter.items())),
        "metodo_conteo": dict(sorted(method_counter.items())),
        "grupbalance_sin_denominador": sorted(set(sin_denominador)),
        "factor_min": min(factor_values) if factor_values else None,
        "factor_max": max(factor_values) if factor_values else None,
        "factor_promedio_simple": sum(factor_values) / len(factor_values) if factor_values else None,
        "asignacion_dx_rows_read": rows_read_asignacion_dx,
        "asignacion_dx_rows_without_grupbalance": rows_without_grupbalance,
        "asignacion_dx_rows_matching_contract": rows_matching_contract,
    }

    if summary_path:
        summary_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "yymm": yymm,
        "methodology": summary["methodology"],
        "filters": {
            "suministrador_objetivo": suministrador_objetivo,
            "suministrador_objetivo_normalized": suministrador_objetivo_norm,
            "codigo_cne_prefix": codigo_cne_prefix,
        },
        "inputs": {
            "config": str(config_path) if config_path else None,
            "master": str(master_path) if master_path else None,
            "asignacion_dx": str(asignacion_dx_path),
        },
        "outputs": {
            "factores": str(output_factors_path),
            "summary": str(summary_path) if summary_path else None,
            "manifest": str(manifest_path) if manifest_path else None,
        },
        "schema": {
            "output_fields": OUTPUT_FIELDS,
        },
        "metrics": {
            "propietarios_total": len(rows_out),
            "propietarios_directos": directos,
            "propietarios_asignacion_dx": asignacion_dx,
            "estado_conteo": dict(sorted(state_counter.items())),
            "metodo_conteo": dict(sorted(method_counter.items())),
            "grupbalance_sin_denominador": sorted(set(sin_denominador)),
            "asignacion_dx_rows_read": rows_read_asignacion_dx,
            "asignacion_dx_rows_without_grupbalance": rows_without_grupbalance,
            "asignacion_dx_rows_matching_contract": rows_matching_contract,
        },
    }

    if manifest_path:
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
            "Calcula factores mensuales de asignación DX para DVC. "
            "Estos factores se aplican igual sobre retiros 15min o sobre salidas legacy 1h."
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
    yyyymm, yymm = period_ids(periodo_input)

    repo_root = find_project_root(Path(__file__).resolve().parent)

    config_path = (
        Path(args.config).resolve()
        if args.config
        else (repo_root / "config" / "dvc_transform_retiros.json").resolve()
    )
    cfg = load_json(config_path)
    LOGGER.info("Config cargado: %s", config_path)

    methodology_cfg = cfg.get("methodology") or {}

    paths_cfg = cfg.get("paths") or {}
    processed_dir = resolve_path(repo_root, str(paths_cfg.get("processed_dir", "data/processed")))
    inputs_master_dir = resolve_path(repo_root, str(paths_cfg.get("inputs_master_dir", "inputs/master")))
    inputs_monthly_dir = resolve_path(repo_root, str(paths_cfg.get("inputs_monthly_dir", "inputs/monthly")))

    input_cfg = cfg.get("input") or {}
    owners_master_subdir = str(input_cfg.get("owners_master_subdir", "dvc")).strip()
    owners_master_filename = str(
        input_cfg.get("owners_master_filename", "propietarios_objetivo_licitacion_2025_02.csv")
    ).strip()
    asignacion_dx_monthly_subdir = str(
        input_cfg.get("asignacion_dx_monthly_subdir", "dvc/asignacion_dx")
    ).strip()
    asignacion_dx_filename_template = str(
        input_cfg.get("asignacion_dx_filename_template", "Asignacion DX {yymm}Def.csv")
    ).strip()
    delimiter = str(input_cfg.get("delimiter", ";"))
    encoding = str(input_cfg.get("encoding", "utf-8"))
    suministrador_objetivo = str(input_cfg.get("suministrador_objetivo", "ENEL_GENERACION")).strip()
    codigo_cne_prefix = str(input_cfg.get("codigo_cne_prefix", "2025/02")).strip()

    output_cfg = cfg.get("output") or {}
    domain_subdir = str(output_cfg.get("domain_subdir", "dvc")).strip()
    stage_subdir_asignacion = str(output_cfg.get("stage_subdir_asignacion", "asignacion")).strip()
    factors_filename = str(
        output_cfg.get("factors_filename_template", "factores_asignacion_dx__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    factors_summary_filename = str(
        output_cfg.get(
            "factors_summary_filename_template",
            "factores_asignacion_dx__{yyyymm}__resumen.json",
        )
    ).format(yyyymm=yyyymm)
    factors_manifest_filename = str(
        output_cfg.get(
            "factors_manifest_filename_template",
            "factores_asignacion_dx__{yyyymm}__manifest.json",
        )
    ).format(yyyymm=yyyymm)

    master_path = (inputs_master_dir / owners_master_subdir / owners_master_filename).resolve()
    asignacion_dx_path = (
        inputs_monthly_dir
        / yyyymm
        / Path(asignacion_dx_monthly_subdir)
        / asignacion_dx_filename_template.format(yymm=yymm)
    ).resolve()

    output_dir = (processed_dir / yyyymm / domain_subdir / stage_subdir_asignacion).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    factors_path = output_dir / factors_filename
    summary_path = output_dir / factors_summary_filename
    manifest_path = output_dir / factors_manifest_filename

    LOGGER.info("Maestro: %s", master_path)
    LOGGER.info("Asignación DX: %s", asignacion_dx_path)
    LOGGER.info("Salida factores: %s", factors_path)

    master_rows = load_master(master_path, delimiter=delimiter)

    result = calcular_factores_dx(
        master_rows=master_rows,
        asignacion_dx_path=asignacion_dx_path,
        output_factors_path=factors_path,
        yyyymm=yyyymm,
        yymm=yymm,
        delimiter=delimiter,
        encoding=encoding,
        suministrador_objetivo=suministrador_objetivo,
        codigo_cne_prefix=codigo_cne_prefix,
        summary_path=summary_path,
        manifest_path=manifest_path,
        config_path=config_path,
        master_path=master_path,
        methodology=methodology_cfg,
    )

    summary = result["summary"]

    LOGGER.info("Factores DX OK")
    LOGGER.info("Archivo factores: %s", factors_path)
    LOGGER.info("Archivo resumen: %s", summary_path)
    LOGGER.info("Archivo manifest: %s", manifest_path)
    LOGGER.info("Propietarios total: %s", summary["propietarios_total"])
    LOGGER.info("Directos: %s", summary["propietarios_directos"])
    LOGGER.info("Asignación DX: %s", summary["propietarios_asignacion_dx"])

    if summary["grupbalance_sin_denominador"]:
        LOGGER.warning(
            "Grupbalance sin denominador: %s",
            ", ".join(summary["grupbalance_sin_denominador"]),
        )


if __name__ == "__main__":
    main()