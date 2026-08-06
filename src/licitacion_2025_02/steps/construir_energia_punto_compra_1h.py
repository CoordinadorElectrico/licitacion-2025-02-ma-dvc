#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
LEGACY / DIAGNÓSTICO

Este script construye energía en punto de compra con granularidad horaria.

A partir de la metodología objetivo v0.2.0, esta salida NO debe alimentar
el cálculo productivo de DVC, porque opera sobre retiros asignados 1h y mantiene
una consolidación temporal previa a la valorización quinceminutal.

Uso permitido:
- reproducir la línea base v0.1.0;
- generar comparación metodológica;
- revisar diferencias contra la metodología quinceminutal;
- diagnóstico operativo.

La metodología productiva debe usar construir_energia_punto_compra_15min.py.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple


LOGGER = logging.getLogger("dvc_pto_compra")

LEGACY_NOTICE = (
    "Ejecución legacy: construir_energia_punto_compra_1h.py construye energía "
    "en punto de compra a resolución horaria. Esta salida no debe alimentar "
    "la metodología productiva DVC v0.2.0."
)

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")

EPS = 1e-9


def _utc_now_iso() -> str:
    return datetime.utcnow().replace(microsecond=0).isoformat() + "Z"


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
    return json.loads(text)


def resolve_path(root: Path, maybe_rel: str) -> Path:
    p = Path(maybe_rel)
    return (root / p).resolve() if not p.is_absolute() else p.resolve()


def period_ids(period: str) -> tuple[str, str, int, int]:
    s = period.strip()

    m = PERIOD_RE.match(s)
    if m:
        yyyy = int(m.group("y"))
        mm = int(m.group("m"))
        return f"{yyyy}{mm:02d}", f"{str(yyyy)[2:]}{mm:02d}", yyyy, mm

    m = YYYYMM_RE.match(s)
    if m:
        yyyy = int(m.group("y"))
        mm = int(m.group("m"))
        return f"{yyyy}{mm:02d}", f"{str(yyyy)[2:]}{mm:02d}", yyyy, mm

    m = YYMM_RE.match(s)
    if m:
        yyyy = 2000 + int(m.group("yy"))
        mm = int(m.group("mm"))
        return f"{yyyy}{mm:02d}", f"{str(yyyy)[2:]}{mm:02d}", yyyy, mm

    raise ValueError(f"Periodo no reconocido: {period}")


def semester_id_from_year_month(year: int, month: int) -> str:
    return f"{year}S1" if month <= 6 else f"{year}S2"


def normalize(value: Any) -> str:
    return str(value).strip().upper()


def normalize_header(value: str) -> str:
    """
    Normaliza encabezados:
    - quita BOM
    - quita acentos
    - pasa a minúscula
    - reemplaza separadores por underscore
    """
    s = str(value).replace("\ufeff", "").strip()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s


def open_text_file(path: Path, encoding: str):
    enc = "utf-8-sig" if encoding.lower().replace("_", "-") == "utf-8" else encoding
    return path.open("r", encoding=enc, errors="replace", newline="")


def write_csv(path: Path, fieldnames: List[str], rows: List[Dict[str, Any]], delimiter: str = ";") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=delimiter)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def load_csv_as_dicts_normalized(path: Path, delimiter: str = ";", encoding: str = "utf-8") -> List[Dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"No existe: {path}")

    with open_text_file(path, encoding) as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado: {path}")

        norm_map = {normalize_header(h): h for h in reader.fieldnames}
        rows_out: List[Dict[str, str]] = []

        for row in reader:
            normalized_row = {}
            for norm_key, original_key in norm_map.items():
                normalized_row[norm_key] = row.get(original_key, "")
            rows_out.append(normalized_row)

        if not rows_out:
            LOGGER.warning("Archivo sin filas de datos: %s", path)

        return rows_out


def load_master_owners(path: Path, delimiter: str = ";", encoding: str = "utf-8") -> Dict[str, Dict[str, str]]:
    rows = load_csv_as_dicts_normalized(path, delimiter=delimiter, encoding=encoding)
    required = {"nombre_corto", "zona_licitacion", "metodo_asignacion"}
    available = set(rows[0].keys()) if rows else set()
    missing = required - available
    if missing:
        raise ValueError(f"Faltan columnas en maestro propietarios: {sorted(missing)}")

    out = {}
    for row in rows:
        key = normalize(row["nombre_corto"])
        out[key] = {
            "nombre_corto": str(row["nombre_corto"]).strip(),
            "zona_licitacion": str(row["zona_licitacion"]).strip(),
            "metodo_asignacion": str(row["metodo_asignacion"]).strip(),
        }
    return out


def load_factors_dx(path: Path, delimiter: str = ";", encoding: str = "utf-8") -> Dict[str, float]:
    rows = load_csv_as_dicts_normalized(path, delimiter=delimiter, encoding=encoding)
    required = {"nombre_corto", "factor_licitacion_2025_02"}
    available = set(rows[0].keys()) if rows else set()
    missing = required - available
    if missing:
        raise ValueError(f"Faltan columnas en factores DX: {sorted(missing)}")

    out = {}
    for row in rows:
        out[normalize(row["nombre_corto"])] = float(str(row["factor_licitacion_2025_02"]).strip() or "0")
    return out


def load_barra_dict(path: Path, delimiter: str = ";", encoding: str = "utf-8") -> Dict[Tuple[str, str], str]:
    rows = load_csv_as_dicts_normalized(path, delimiter=delimiter, encoding=encoding)
    required = {"nombre_barra", "tension", "barra_fr"}
    available = set(rows[0].keys()) if rows else set()
    missing = required - available
    if missing:
        raise ValueError(
            f"Faltan columnas en diccionario de barras: {sorted(missing)} | "
            f"columnas detectadas={sorted(available)} | archivo={path}"
        )

    out = {}
    for row in rows:
        key = (normalize(row["nombre_barra"]), str(row["tension"]).strip())
        out[key] = str(row["barra_fr"]).strip()
    return out


def load_puntos_compra_validos(path: Path, delimiter: str = ";", encoding: str = "utf-8") -> Set[str]:
    rows = load_csv_as_dicts_normalized(path, delimiter=delimiter, encoding=encoding)
    available = set(rows[0].keys()) if rows else set()
    if "barra_pto_compra" not in available:
        raise ValueError(
            f"El catálogo de puntos de compra debe tener columna 'Barra_Pto_Compra' | "
            f"columnas detectadas={sorted(available)} | archivo={path}"
        )
    return {str(row["barra_pto_compra"]).strip() for row in rows if str(row["barra_pto_compra"]).strip()}


def load_restricciones_cge(path: Path, delimiter: str = ";", encoding: str = "utf-8") -> Dict[str, Set[str]]:
    rows = load_csv_as_dicts_normalized(path, delimiter=delimiter, encoding=encoding)
    required = {"zona_licitacion", "barra_pto_compra"}
    available = set(rows[0].keys()) if rows else set()
    missing = required - available
    if missing:
        raise ValueError(
            f"Faltan columnas en restricciones CGE: {sorted(missing)} | "
            f"columnas detectadas={sorted(available)} | archivo={path}"
        )

    out: Dict[str, Set[str]] = defaultdict(set)
    for row in rows:
        zona = str(row["zona_licitacion"]).strip()
        barra = str(row["barra_pto_compra"]).strip()
        if zona and barra:
            out[zona].add(barra)
    return dict(out)


def load_fr_normalized(path: Path, delimiter: str = ";", encoding: str = "utf-8") -> Dict[str, Dict[str, Any]]:
    rows = load_csv_as_dicts_normalized(path, delimiter=delimiter, encoding=encoding)
    required = {"barra_retiro_fr", "sistema", "barra_pto_compra", "fr"}
    available = set(rows[0].keys()) if rows else set()
    missing = required - available
    if missing:
        raise ValueError(
            f"Faltan columnas en FR normalizados: {sorted(missing)} | "
            f"columnas detectadas={sorted(available)} | archivo={path}"
        )

    out: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        barra_fr = str(row["barra_retiro_fr"]).strip()
        sistema = str(row["sistema"]).strip()
        barra_pc = str(row["barra_pto_compra"]).strip()
        fr = float(str(row["fr"]).strip() or "0")

        if barra_fr not in out:
            out[barra_fr] = {"sistema": sistema, "entries": []}
        else:
            if out[barra_fr]["sistema"] != sistema:
                raise ValueError(f"Barra FR con más de un sistema: {barra_fr}")

        out[barra_fr]["entries"].append((barra_pc, fr))

    return out


def load_factor_perdidas(path: Path, delimiter: str = ";", encoding: str = "utf-8") -> Dict[str, float]:
    rows = load_csv_as_dicts_normalized(path, delimiter=delimiter, encoding=encoding)
    required = {"sistema", "factor_perdidas"}
    available = set(rows[0].keys()) if rows else set()
    missing = required - available
    if missing:
        raise ValueError(
            f"Faltan columnas en factores de pérdidas: {sorted(missing)} | "
            f"columnas detectadas={sorted(available)} | archivo={path}"
        )

    out = {}
    for row in rows:
        out[str(row["sistema"]).strip()] = float(str(row["factor_perdidas"]).strip() or "0")
    return out


def parse_datetime_flexible(value: str) -> datetime:
    s = str(value).strip()
    for fmt in ("%d-%m-%Y %H:%M", "%d-%m-%Y %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f"No se pudo parsear Fecha_Medicion: {value}")


def hours_in_month(year: int, month: int) -> List[Tuple[int, str]]:
    dt = datetime(year, month, 1, 0, 0)
    if month == 12:
        dt_end = datetime(year + 1, 1, 1, 0, 0)
    else:
        dt_end = datetime(year, month + 1, 1, 0, 0)

    out = []
    hour_idx = 1
    while dt < dt_end:
        out.append((hour_idx, dt.strftime("%d-%m-%Y %H:%M")))
        dt += timedelta(hours=1)
        hour_idx += 1
    return out


def cge_restriction_applies(metodo_asignacion: str) -> bool:
    return normalize(metodo_asignacion) == "DIRECTO"


def build_energy_to_purchase(
    input_zone_path: Path,
    zone_code: str,
    *,
    owners_map: Dict[str, Dict[str, str]],
    factors_dx: Dict[str, float],
    barra_dict: Dict[Tuple[str, str], str],
    fr_map: Dict[str, Dict[str, Any]],
    puntos_compra_validos: Set[str],
    restricciones_cge: Dict[str, Set[str]],
    factor_perdidas_map: Dict[str, float],
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]], Dict[Tuple[str, int, str], float]]:
    input_rows = load_csv_as_dicts_normalized(input_zone_path, delimiter=delimiter, encoding=encoding)

    required = {
        "nombre_barra", "tension", "clave", "hora", "fecha_medicion",
        "descripcion", "medida_3", "nombre_corto"
    }
    available = set(input_rows[0].keys()) if input_rows else set()
    missing = required - available
    if missing:
        raise ValueError(
            f"Faltan columnas en {input_zone_path.name}: {sorted(missing)} | "
            f"columnas detectadas={sorted(available)}"
        )

    aggregations: Dict[Tuple[str, int, str], float] = defaultdict(float)
    audit_rows: List[Dict[str, Any]] = []
    adjustments_rows: List[Dict[str, Any]] = []
    missing_rows: List[Dict[str, Any]] = []

    for row in input_rows:
        nombre_barra = str(row["nombre_barra"]).strip()
        tension = str(row["tension"]).strip()
        clave = str(row["clave"]).strip()
        hora = int(float(str(row["hora"]).strip()))
        fecha_medicion = str(row["fecha_medicion"]).strip()
        descripcion = str(row["descripcion"]).strip()
        medida_3 = float(str(row["medida_3"]).strip() or "0")
        nombre_corto = str(row["nombre_corto"]).strip()
        nombre_corto_norm = normalize(nombre_corto)

        if nombre_corto_norm not in owners_map:
            raise ValueError(f"Nombre_Corto no existe en maestro: {nombre_corto}")

        meta = owners_map[nombre_corto_norm]
        if meta["zona_licitacion"] != zone_code:
            raise ValueError(
                f"Nombre_Corto {nombre_corto} viene en archivo {zone_code} pero su maestro dice {meta['zona_licitacion']}"
            )

        factor_dx = factors_dx.get(nombre_corto_norm)
        if factor_dx is None:
            raise ValueError(f"No existe factor DX para: {nombre_corto}")

        dict_key = (normalize(nombre_barra), tension)
        barra_fr = barra_dict.get(dict_key)
        if not barra_fr:
            missing_rows.append({
                "zona_licitacion": zone_code,
                "nombre_barra": nombre_barra,
                "tension": tension,
                "clave": clave,
                "Hora": hora,
                "Fecha_Medicion": fecha_medicion,
                "Nombre_Corto": nombre_corto,
                "motivo": "SIN_DICCIONARIO_BARRA_FR",
            })
            continue

        if barra_fr not in fr_map:
            missing_rows.append({
                "zona_licitacion": zone_code,
                "nombre_barra": nombre_barra,
                "tension": tension,
                "clave": clave,
                "Hora": hora,
                "Fecha_Medicion": fecha_medicion,
                "Nombre_Corto": nombre_corto,
                "motivo": "SIN_FACTORES_FR",
                "barra_fr": barra_fr,
            })
            continue

        sistema = fr_map[barra_fr]["sistema"]
        factor_perdidas = factor_perdidas_map.get(sistema)
        if factor_perdidas is None:
            raise ValueError(f"No existe factor de pérdidas para sistema {sistema}")

        valid_entries = []
        for barra_pc, fr in fr_map[barra_fr]["entries"]:
            if barra_pc not in puntos_compra_validos:
                missing_rows.append({
                    "zona_licitacion": zone_code,
                    "nombre_barra": nombre_barra,
                    "tension": tension,
                    "clave": clave,
                    "Hora": hora,
                    "Fecha_Medicion": fecha_medicion,
                    "Nombre_Corto": nombre_corto,
                    "motivo": "BARRA_PTO_COMPRA_FUERA_CATALOGO",
                    "barra_fr": barra_fr,
                    "Barra_Pto_Compra": barra_pc,
                })
                continue
            valid_entries.append((barra_pc, fr))

        if not valid_entries:
            continue

        ajuste_cge_aplicado = False
        motivo_ajuste = ""

        if cge_restriction_applies(meta["metodo_asignacion"]):
            permitidas = restricciones_cge.get(zone_code, set())
            if not permitidas:
                raise ValueError(f"No hay restricciones CGE cargadas para zona {zone_code}")

            fr_habilitado_sum = sum(fr for barra_pc, fr in valid_entries if barra_pc in permitidas)

            if fr_habilitado_sum <= EPS:
                missing_rows.append({
                    "zona_licitacion": zone_code,
                    "nombre_barra": nombre_barra,
                    "tension": tension,
                    "clave": clave,
                    "Hora": hora,
                    "Fecha_Medicion": fecha_medicion,
                    "Nombre_Corto": nombre_corto,
                    "motivo": "FR_CGE_SIN_BARRAS_PERMITIDAS",
                    "barra_fr": barra_fr,
                    "sistema": sistema,
                })
                continue

            adjusted_entries = []
            for barra_pc, fr in valid_entries:
                if barra_pc in permitidas:
                    fr_adj = fr / fr_habilitado_sum
                else:
                    fr_adj = 0.0
                adjusted_entries.append((barra_pc, fr, fr_adj))

            ajuste_cge_aplicado = True
            motivo_ajuste = "RESTRICCION_CGE_Y_REESCALADO"

            adjustments_rows.append({
                "zona_licitacion": zone_code,
                "nombre_barra": nombre_barra,
                "tension": tension,
                "clave": clave,
                "Hora": hora,
                "Fecha_Medicion": fecha_medicion,
                "Nombre_Corto": nombre_corto,
                "barra_fr": barra_fr,
                "sistema": sistema,
                "suma_fr_original": f"{sum(fr for _, fr in valid_entries):.12f}",
                "suma_fr_habilitada": f"{fr_habilitado_sum:.12f}",
                "suma_fr_ajustada": f"{sum(fr_adj for _, _, fr_adj in adjusted_entries):.12f}",
            })
        else:
            adjusted_entries = [(barra_pc, fr, fr) for barra_pc, fr in valid_entries]

        suma_fr_final = sum(fr_adj for _, _, fr_adj in adjusted_entries)
        if not math.isclose(suma_fr_final, 1.0, rel_tol=0.0, abs_tol=1e-6):
            missing_rows.append({
                "zona_licitacion": zone_code,
                "nombre_barra": nombre_barra,
                "tension": tension,
                "clave": clave,
                "Hora": hora,
                "Fecha_Medicion": fecha_medicion,
                "Nombre_Corto": nombre_corto,
                "motivo": "SUMA_FR_FINAL_DISTINTA_DE_1",
                "barra_fr": barra_fr,
                "sistema": sistema,
                "suma_fr_final": f"{suma_fr_final:.12f}",
            })
            continue

        for barra_pc, fr_original, fr_ajustado in adjusted_entries:
            if fr_ajustado <= EPS:
                continue

            energia_pto_compra = medida_3 * fr_ajustado * factor_perdidas
            aggregations[(barra_pc, hora, fecha_medicion)] += energia_pto_compra

            audit_rows.append({
                "zona_licitacion": zone_code,
                "nombre_barra_retiro": nombre_barra,
                "tension_retiro": tension,
                "barra_fr": barra_fr,
                "sistema_fr": sistema,
                "factor_perdidas": f"{factor_perdidas:.12f}",
                "clave": clave,
                "Hora": hora,
                "Fecha_Medicion": fecha_medicion,
                "Nombre_Corto": nombre_corto,
                "metodo_asignacion": meta["metodo_asignacion"],
                "factor_asignacion_dx": f"{factor_dx:.12f}",
                "medida_3_retiro_asignada": f"{medida_3:.12f}",
                "Barra_Pto_Compra": barra_pc,
                "fr_original": f"{fr_original:.12f}",
                "fr_ajustado": f"{fr_ajustado:.12f}",
                "ajuste_cge_aplicado": "SI" if ajuste_cge_aplicado else "NO",
                "motivo_ajuste": motivo_ajuste,
                "energia_punto_compra": f"{energia_pto_compra:.12f}",
            })

    return audit_rows, adjustments_rows, missing_rows, dict(aggregations)


def build_final_zone_rows(
    energy_acc: Dict[Tuple[str, int, str], float],
    year: int,
    month: int,
) -> List[Dict[str, Any]]:
    bars_with_non_zero = {
        barra for (barra, _, _), energia in energy_acc.items()
        if abs(energia) > EPS
    }

    all_hours = hours_in_month(year, month)
    rows_out: List[Dict[str, Any]] = []

    for barra in sorted(bars_with_non_zero):
        for hora, fecha_str in all_hours:
            energia = energy_acc.get((barra, hora, fecha_str), 0.0)
            rows_out.append({
                "Barra_Pto_Compra": barra,
                "Hora": hora,
                "Fecha_Medicion": fecha_str,
                "medida_3": f"{energia:.12f}",
            })

    return rows_out


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Construye energía referida a punto de compra (1h).")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--periodo", type=str, help="Periodo YYYY-MM o YYYYMM")
    g.add_argument("--yymm", type=str, help="Periodo YYMM")
    p.add_argument("--config", type=str, default=None)
    p.add_argument("--log-level", type=str, default="INFO")
    return p


def main() -> None:
    args = build_arg_parser().parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    LOGGER.warning(LEGACY_NOTICE)

    periodo_input = args.yymm.strip() if args.yymm else args.periodo.strip()
    yyyymm, _, year, month = period_ids(periodo_input)
    semester_id = semester_id_from_year_month(year, month)

    repo_root = find_project_root(Path(__file__).resolve().parent)
    cfg_path = Path(args.config).resolve() if args.config else (repo_root / "config" / "dvc_pto_compra.json")
    cfg = load_json(cfg_path)

    paths_cfg = cfg.get("paths") or {}
    processed_dir = resolve_path(repo_root, paths_cfg.get("processed_dir", "data/processed"))
    staging_dir = resolve_path(repo_root, paths_cfg.get("staging_dir", "data/staging"))
    inputs_master_dir = resolve_path(repo_root, paths_cfg.get("inputs_master_dir", "inputs/master"))
    inputs_semester_dir = resolve_path(repo_root, paths_cfg.get("inputs_semester_dir", "inputs/semester"))
    inputs_annual_dir = resolve_path(repo_root, paths_cfg.get("inputs_annual_dir", "inputs/annual"))

    input_cfg = cfg.get("input") or {}
    domain_subdir = str(input_cfg.get("domain_subdir", "dvc")).strip()
    retiros_stage_subdir = str(input_cfg.get("retiros_asignados_stage_subdir", "retiros_asignados_1h")).strip()
    retiros_z2_name = str(input_cfg.get("retiros_z2_filename_template", "retiros_asignados_1h__z2__{yyyymm}.csv")).format(yyyymm=yyyymm)
    retiros_z3_name = str(input_cfg.get("retiros_z3_filename_template", "retiros_asignados_1h__z3__{yyyymm}.csv")).format(yyyymm=yyyymm)
    factors_stage_subdir = str(input_cfg.get("factors_stage_subdir", "asignacion")).strip()
    factors_name = str(input_cfg.get("factors_filename_template", "factores_asignacion_dx__{yyyymm}.csv")).format(yyyymm=yyyymm)
    owners_master_subdir = str(input_cfg.get("owners_master_subdir", "dvc")).strip()
    owners_master_filename = str(input_cfg.get("owners_master_filename", "propietarios_objetivo_licitacion_2025_02.csv")).strip()
    semester_dvc_subdir = str(input_cfg.get("semester_dvc_subdir", "dvc")).strip()
    barra_dict_name = str(input_cfg.get("barra_dict_filename_template", "diccionario_barras_retiro_fr__{semester_id}.csv")).format(semester_id=semester_id)
    puntos_compra_name = str(input_cfg.get("puntos_compra_filename_template", "puntos_compra_licitacion_2025_02__{semester_id}.csv")).format(semester_id=semester_id)
    annual_dvc_subdir = str(input_cfg.get("annual_dvc_subdir", "dvc")).strip()
    restricciones_name = str(input_cfg.get("restricciones_cge_filename_template", "restricciones_puntos_compra_cge__{year}.csv")).format(year=year)
    delimiter = str(input_cfg.get("delimiter", ";"))
    encoding = str(input_cfg.get("encoding", "utf-8"))

    output_cfg = cfg.get("output") or {}
    reference_stage_subdir = str(output_cfg.get("reference_stage_subdir", "reference")).strip()
    pto_compra_stage_subdir = str(output_cfg.get("pto_compra_stage_subdir", "pto_compra_1h")).strip()
    fr_normalized_name = str(output_cfg.get("fr_normalized_filename_template", "fr_normalizados__{semester_id}.csv")).format(semester_id=semester_id)
    perdidas_name = str(output_cfg.get("perdidas_filename_template", "factores_perdidas__{yyyymm}.csv")).format(yyyymm=yyyymm)
    z2_out_name = str(output_cfg.get("z2_filename_template", "energia_pto_compra_1h__z2__{yyyymm}.csv")).format(yyyymm=yyyymm)
    z3_out_name = str(output_cfg.get("z3_filename_template", "energia_pto_compra_1h__z3__{yyyymm}.csv")).format(yyyymm=yyyymm)
    audit_name = str(output_cfg.get("audit_filename_template", "energia_pto_compra_1h__{yyyymm}__detalle_auditoria.csv")).format(yyyymm=yyyymm)
    fr_adjust_name = str(output_cfg.get("fr_adjustments_filename_template", "energia_pto_compra_1h__{yyyymm}__fr_ajustados_cge.csv")).format(yyyymm=yyyymm)
    missing_name = str(output_cfg.get("missing_fr_filename_template", "energia_pto_compra_1h__{yyyymm}__barras_retiro_sin_fr.csv")).format(yyyymm=yyyymm)
    summary_name = str(output_cfg.get("summary_filename_template", "energia_pto_compra_1h__{yyyymm}__resumen.json")).format(yyyymm=yyyymm)
    manifest_name = str(output_cfg.get("manifest_filename_template", "energia_pto_compra_1h__{yyyymm}__manifest.json")).format(yyyymm=yyyymm)

    owners_path = (inputs_master_dir / owners_master_subdir / owners_master_filename).resolve()
    factors_dx_path = (processed_dir / yyyymm / domain_subdir / factors_stage_subdir / factors_name).resolve()
    retiros_z2_path = (processed_dir / yyyymm / domain_subdir / retiros_stage_subdir / retiros_z2_name).resolve()
    retiros_z3_path = (processed_dir / yyyymm / domain_subdir / retiros_stage_subdir / retiros_z3_name).resolve()
    barra_dict_path = (
        inputs_semester_dir / semester_id / semester_dvc_subdir / "diccionario_barras_retiro" / barra_dict_name
    ).resolve()
    puntos_compra_path = (
        inputs_semester_dir / semester_id / semester_dvc_subdir / "puntos_compra" / puntos_compra_name
    ).resolve()
    restricciones_cge_path = (
        inputs_annual_dir / str(year) / annual_dvc_subdir / "restricciones_cge" / restricciones_name
    ).resolve()
    fr_normalized_path = (
        staging_dir / yyyymm / "dvc" / reference_stage_subdir / fr_normalized_name
    ).resolve()
    perdidas_path = (
        staging_dir / yyyymm / "dvc" / reference_stage_subdir / perdidas_name
    ).resolve()

    LOGGER.info("Maestro propietarios: %s", owners_path)
    LOGGER.info("Factores DX: %s", factors_dx_path)
    LOGGER.info("Retiros Z2: %s", retiros_z2_path)
    LOGGER.info("Retiros Z3: %s", retiros_z3_path)
    LOGGER.info("Diccionario barras FR: %s", barra_dict_path)
    LOGGER.info("FR normalizados: %s", fr_normalized_path)
    LOGGER.info("Puntos de compra: %s", puntos_compra_path)
    LOGGER.info("Restricciones CGE: %s", restricciones_cge_path)
    LOGGER.info("Factores pérdidas: %s", perdidas_path)

    owners_map = load_master_owners(owners_path, delimiter=delimiter, encoding=encoding)
    factors_dx = load_factors_dx(factors_dx_path, delimiter=delimiter, encoding=encoding)
    barra_dict = load_barra_dict(barra_dict_path, delimiter=delimiter, encoding=encoding)
    puntos_compra_validos = load_puntos_compra_validos(puntos_compra_path, delimiter=delimiter, encoding=encoding)
    restricciones_cge = load_restricciones_cge(restricciones_cge_path, delimiter=delimiter, encoding=encoding)
    fr_map = load_fr_normalized(fr_normalized_path, delimiter=delimiter, encoding=encoding)
    factor_perdidas_map = load_factor_perdidas(perdidas_path, delimiter=delimiter, encoding=encoding)

    out_dir = (processed_dir / yyyymm / domain_subdir / pto_compra_stage_subdir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    audit_all = []
    adjustments_all = []
    missing_all = []

    audit_z2, adj_z2, miss_z2, acc_z2 = build_energy_to_purchase(
        retiros_z2_path,
        "Z2",
        owners_map=owners_map,
        factors_dx=factors_dx,
        barra_dict=barra_dict,
        fr_map=fr_map,
        puntos_compra_validos=puntos_compra_validos,
        restricciones_cge=restricciones_cge,
        factor_perdidas_map=factor_perdidas_map,
        delimiter=delimiter,
        encoding=encoding,
    )

    audit_z3, adj_z3, miss_z3, acc_z3 = build_energy_to_purchase(
        retiros_z3_path,
        "Z3",
        owners_map=owners_map,
        factors_dx=factors_dx,
        barra_dict=barra_dict,
        fr_map=fr_map,
        puntos_compra_validos=puntos_compra_validos,
        restricciones_cge=restricciones_cge,
        factor_perdidas_map=factor_perdidas_map,
        delimiter=delimiter,
        encoding=encoding,
    )

    audit_all.extend(audit_z2)
    audit_all.extend(audit_z3)
    adjustments_all.extend(adj_z2)
    adjustments_all.extend(adj_z3)
    missing_all.extend(miss_z2)
    missing_all.extend(miss_z3)

    rows_z2 = build_final_zone_rows(acc_z2, year, month)
    rows_z3 = build_final_zone_rows(acc_z3, year, month)

    z2_out_path = out_dir / z2_out_name
    z3_out_path = out_dir / z3_out_name
    audit_out_path = out_dir / audit_name
    fr_adjust_out_path = out_dir / fr_adjust_name
    missing_out_path = out_dir / missing_name
    summary_out_path = out_dir / summary_name
    manifest_out_path = out_dir / manifest_name

    write_csv(z2_out_path, ["Barra_Pto_Compra", "Hora", "Fecha_Medicion", "medida_3"], rows_z2, delimiter=delimiter)
    write_csv(z3_out_path, ["Barra_Pto_Compra", "Hora", "Fecha_Medicion", "medida_3"], rows_z3, delimiter=delimiter)

    write_csv(
        audit_out_path,
        [
            "zona_licitacion", "nombre_barra_retiro", "tension_retiro", "barra_fr", "sistema_fr",
            "factor_perdidas", "clave", "Hora", "Fecha_Medicion", "Nombre_Corto",
            "metodo_asignacion", "factor_asignacion_dx", "medida_3_retiro_asignada",
            "Barra_Pto_Compra", "fr_original", "fr_ajustado",
            "ajuste_cge_aplicado", "motivo_ajuste", "energia_punto_compra"
        ],
        audit_all,
        delimiter=delimiter,
    )

    write_csv(
        fr_adjust_out_path,
        [
            "zona_licitacion", "nombre_barra", "tension", "clave", "Hora", "Fecha_Medicion",
            "Nombre_Corto", "barra_fr", "sistema", "suma_fr_original",
            "suma_fr_habilitada", "suma_fr_ajustada"
        ],
        adjustments_all,
        delimiter=delimiter,
    )

    missing_fields = sorted({k for row in missing_all for k in row.keys()}) if missing_all else ["motivo"]
    write_csv(missing_out_path, missing_fields, missing_all, delimiter=delimiter)

    summary = {
        "created_at_utc": _utc_now_iso(),
        "filas_output_z2": len(rows_z2),
        "filas_output_z3": len(rows_z3),
        "filas_auditoria": len(audit_all),
        "ajustes_cge": len(adjustments_all),
        "incidencias_fr": len(missing_all),
        "barras_pto_compra_z2": len({r["Barra_Pto_Compra"] for r in rows_z2}),
        "barras_pto_compra_z3": len({r["Barra_Pto_Compra"] for r in rows_z3}),
    }

    summary_out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "inputs": {
            "retiros_z2": str(retiros_z2_path),
            "retiros_z3": str(retiros_z3_path),
            "owners_master": str(owners_path),
            "factors_dx": str(factors_dx_path),
            "barra_dict": str(barra_dict_path),
            "fr_normalized": str(fr_normalized_path),
            "puntos_compra_validos": str(puntos_compra_path),
            "restricciones_cge": str(restricciones_cge_path),
            "factor_perdidas": str(perdidas_path),
        },
        "outputs": {
            "z2": str(z2_out_path),
            "z3": str(z3_out_path),
            "audit": str(audit_out_path),
            "fr_adjustments": str(fr_adjust_out_path),
            "missing_fr": str(missing_out_path),
            "summary": str(summary_out_path),
        },
        "metrics": summary,
    }

    manifest_out_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    LOGGER.info("Energía en punto de compra OK")
    LOGGER.info("Archivo Z2: %s", z2_out_path)
    LOGGER.info("Archivo Z3: %s", z3_out_path)
    LOGGER.info("Auditoría: %s", audit_out_path)
    LOGGER.info("FR ajustados CGE: %s", fr_adjust_out_path)
    LOGGER.info("Incidencias FR: %s", missing_out_path)
    LOGGER.info("Resumen: %s", summary_out_path)
    LOGGER.info("Manifest: %s", manifest_out_path)
    LOGGER.info("Métricas: %s", summary)


if __name__ == "__main__":
    main()
