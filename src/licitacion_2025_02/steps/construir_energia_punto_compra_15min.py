#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import math
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple


LOGGER = logging.getLogger("dvc_pto_compra_15min")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")

EPS = 1e-9

SIGN_CONVENTION = {
    "energy_unit": "kWh",
    "energy_sign": (
        "energia_pto_compra_kwh mantiene el signo de medida_3 de los balances. "
        "En la valorización DVC, la conversión a MWh positivos para retiro debe "
        "centralizarse como energia_mwh = energia_pto_compra_kwh / -1000, "
        "si se mantiene la convención histórica de balance."
    ),
    "conversion_to_mwh_for_dvc": "energia_mwh = energia_pto_compra_kwh / -1000",
}

FINAL_OUTPUT_FIELDS = [
    "fecha",
    "hora",
    "cuarto_hora",
    "timestamp_intervalo",
    "zona",
    "barra_pto_compra",
    "Barra_Pto_Compra",
    "energia_pto_compra_kwh",
    "medida_3",
    "source_rows_count",
    "sign_convention",
]

AUDIT_FIELDS = [
    "fecha",
    "hora",
    "cuarto_hora",
    "timestamp_intervalo",
    "zona",
    "nombre_barra_retiro",
    "tension_retiro",
    "clave",
    "fecha_medicion_original",
    "descripcion",
    "Nombre_Corto",
    "metodo_asignacion",
    "barra_fr",
    "sistema_fr",
    "barra_pto_compra",
    "Barra_Pto_Compra",
    "energia_retiro_kwh",
    "energia_retiro_original_kwh",
    "factor_asignacion",
    "fr",
    "fr_original",
    "fr_ajustado",
    "factor_perdidas",
    "energia_pto_compra_kwh",
    "ajuste_cge_aplicado",
    "motivo_ajuste",
    "sign_convention",
]

FR_ADJUST_FIELDS = [
    "fecha",
    "hora",
    "cuarto_hora",
    "timestamp_intervalo",
    "zona",
    "nombre_barra_retiro",
    "tension_retiro",
    "clave",
    "fecha_medicion_original",
    "Nombre_Corto",
    "barra_fr",
    "sistema",
    "suma_fr_original",
    "suma_fr_habilitada",
    "suma_fr_ajustada",
]

MISSING_BASE_FIELDS = [
    "motivo",
    "zona",
    "nombre_barra_retiro",
    "tension_retiro",
    "clave",
    "fecha",
    "hora",
    "cuarto_hora",
    "timestamp_intervalo",
    "fecha_medicion_original",
    "Nombre_Corto",
    "barra_fr",
    "sistema",
    "barra_pto_compra",
    "Barra_Pto_Compra",
    "detalle",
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


def period_ids(period: str) -> tuple[str, str, int, int]:
    value = period.strip()

    match = PERIOD_RE.match(value)
    if match:
        year = int(match.group("y"))
        month = int(match.group("m"))
        if not (1 <= month <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{year}{month:02d}", f"{str(year)[2:]}{month:02d}", year, month

    match = YYYYMM_RE.match(value)
    if match:
        year = int(match.group("y"))
        month = int(match.group("m"))
        if not (1 <= month <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{year}{month:02d}", f"{str(year)[2:]}{month:02d}", year, month

    match = YYMM_RE.match(value)
    if match:
        year = 2000 + int(match.group("yy"))
        month = int(match.group("mm"))
        if not (1 <= month <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{year}{month:02d}", f"{str(year)[2:]}{month:02d}", year, month

    raise ValueError(
        f"Formato de periodo no reconocido: '{period}'. Usa 'YYYY-MM', 'YYYYMM' o 'YYMM'."
    )


def semester_id_from_year_month(year: int, month: int) -> str:
    if not (1 <= month <= 12):
        raise ValueError(f"Mes inválido para semestre: {month}")

    return f"{year}S1" if month <= 6 else f"{year}S2"


def normalize_header(value: Any) -> str:
    text = str(value).replace("\ufeff", "").strip()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text


def normalize_code(value: Any) -> str:
    text = str(value).strip()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.upper()
    text = re.sub(r"[^A-Z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text


def normalize_owner(value: Any) -> str:
    return str(value).strip().upper()


def normalize_barra(value: Any) -> str:
    return str(value).strip().upper()


def normalize_tension(value: Any) -> str:
    text = str(value).strip().replace(",", ".")
    if not text:
        return ""

    try:
        return str(int(float(text)))
    except ValueError:
        return str(value).strip()


def csv_encoding(encoding: str) -> str:
    normalized = encoding.lower().replace("_", "-")
    return "utf-8-sig" if normalized == "utf-8" else encoding


def parse_float(value: Any) -> float:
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


def parse_optional_int(value: Any) -> Optional[int]:
    text = str(value).strip().replace(",", ".")
    if text == "":
        return None

    try:
        return int(float(text))
    except ValueError:
        return None


def open_text_file(path: Path, encoding: str):
    if not path.exists():
        raise FileNotFoundError(f"No existe archivo: {path}")

    return path.open("r", encoding=csv_encoding(encoding), errors="replace", newline="")


def write_csv(
    path: Path,
    fieldnames: List[str],
    rows: List[Dict[str, Any]],
    delimiter: str = ";",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=fieldnames,
            delimiter=delimiter,
            extrasaction="ignore",
        )
        writer.writeheader()

        for row in rows:
            writer.writerow(row)


def require_columns(
    available: Set[str],
    required: Set[str],
    *,
    source_name: str,
) -> None:
    missing = required - available
    if missing:
        raise ValueError(
            f"Faltan columnas requeridas en {source_name}: {sorted(missing)} | "
            f"columnas detectadas={sorted(available)}"
        )


def load_csv_as_dicts_normalized(
    path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> List[Dict[str, str]]:
    with open_text_file(path, encoding) as file:
        reader = csv.DictReader(file, delimiter=delimiter)

        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado: {path}")

        norm_map = {normalize_header(header): header for header in reader.fieldnames}
        rows: List[Dict[str, str]] = []

        for row in reader:
            normalized_row: Dict[str, str] = {}
            for normalized_key, original_key in norm_map.items():
                value = row.get(original_key, "")
                normalized_row[normalized_key] = "" if value is None else str(value).strip()
            rows.append(normalized_row)

        if not rows:
            LOGGER.warning("Archivo sin filas de datos: %s", path)

        return rows


def load_master_owners(
    path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Dict[str, Dict[str, str]]:
    rows = load_csv_as_dicts_normalized(path, delimiter=delimiter, encoding=encoding)
    available = set(rows[0].keys()) if rows else set()

    require_columns(
        available,
        {"nombre_corto", "zona_licitacion", "metodo_asignacion"},
        source_name=path.name,
    )

    out: Dict[str, Dict[str, str]] = {}

    for row in rows:
        key = normalize_owner(row["nombre_corto"])
        if not key:
            continue

        out[key] = {
            "nombre_corto": str(row["nombre_corto"]).strip(),
            "zona_licitacion": str(row["zona_licitacion"]).strip().upper(),
            "metodo_asignacion": normalize_code(row["metodo_asignacion"]),
        }

    if not out:
        raise ValueError(f"Maestro de propietarios vacío: {path}")

    return out


def load_factors_dx(
    path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Dict[str, float]:
    rows = load_csv_as_dicts_normalized(path, delimiter=delimiter, encoding=encoding)
    available = set(rows[0].keys()) if rows else set()

    require_columns(
        available,
        {"nombre_corto", "factor_licitacion_2025_02"},
        source_name=path.name,
    )

    out: Dict[str, float] = {}

    for row in rows:
        key = normalize_owner(row["nombre_corto"])
        if not key:
            continue

        out[key] = parse_float(row["factor_licitacion_2025_02"])

    if not out:
        raise ValueError(f"Archivo de factores DX vacío: {path}")

    return out


def load_barra_dict(
    path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Dict[Tuple[str, str], str]:
    rows = load_csv_as_dicts_normalized(path, delimiter=delimiter, encoding=encoding)
    available = set(rows[0].keys()) if rows else set()

    require_columns(
        available,
        {"nombre_barra", "tension", "barra_fr"},
        source_name=path.name,
    )

    out: Dict[Tuple[str, str], str] = {}

    for row in rows:
        key = (
            normalize_barra(row["nombre_barra"]),
            normalize_tension(row["tension"]),
        )
        barra_fr = str(row["barra_fr"]).strip()

        if key[0] and key[1] and barra_fr:
            out[key] = barra_fr

    if not out:
        raise ValueError(f"Diccionario de barras retiro-FR vacío: {path}")

    return out


def load_puntos_compra_validos(
    path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Set[str]:
    rows = load_csv_as_dicts_normalized(path, delimiter=delimiter, encoding=encoding)
    available = set(rows[0].keys()) if rows else set()

    require_columns(available, {"barra_pto_compra"}, source_name=path.name)

    puntos = {
        str(row["barra_pto_compra"]).strip()
        for row in rows
        if str(row.get("barra_pto_compra", "")).strip()
    }

    if not puntos:
        raise ValueError(f"Catálogo de puntos de compra vacío: {path}")

    return puntos


def load_restricciones_cge(
    path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Dict[str, Set[str]]:
    rows = load_csv_as_dicts_normalized(path, delimiter=delimiter, encoding=encoding)
    available = set(rows[0].keys()) if rows else set()

    require_columns(
        available,
        {"zona_licitacion", "barra_pto_compra"},
        source_name=path.name,
    )

    out: Dict[str, Set[str]] = defaultdict(set)

    for row in rows:
        zona = str(row["zona_licitacion"]).strip().upper()
        barra = str(row["barra_pto_compra"]).strip()
        if zona and barra:
            out[zona].add(barra)

    if not out:
        raise ValueError(f"Restricciones CGE vacías: {path}")

    return dict(out)


def load_fr_normalized(
    path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Dict[str, Dict[str, Any]]:
    rows = load_csv_as_dicts_normalized(path, delimiter=delimiter, encoding=encoding)
    available = set(rows[0].keys()) if rows else set()

    require_columns(
        available,
        {"barra_retiro_fr", "sistema", "barra_pto_compra", "fr"},
        source_name=path.name,
    )

    out: Dict[str, Dict[str, Any]] = {}

    for row in rows:
        barra_fr = str(row["barra_retiro_fr"]).strip()
        sistema = str(row["sistema"]).strip()
        barra_pc = str(row["barra_pto_compra"]).strip()
        fr = parse_float(row["fr"])

        if not barra_fr or not sistema or not barra_pc:
            continue

        if barra_fr not in out:
            out[barra_fr] = {"sistema": sistema, "entries": []}
        else:
            if out[barra_fr]["sistema"] != sistema:
                raise ValueError(f"Barra FR con más de un sistema: {barra_fr}")

        out[barra_fr]["entries"].append((barra_pc, fr))

    if not out:
        raise ValueError(f"FR normalizados vacíos: {path}")

    return out


def load_factor_perdidas(
    path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Dict[str, float]:
    rows = load_csv_as_dicts_normalized(path, delimiter=delimiter, encoding=encoding)
    available = set(rows[0].keys()) if rows else set()

    require_columns(available, {"sistema", "factor_perdidas"}, source_name=path.name)

    out: Dict[str, float] = {}

    for row in rows:
        sistema = str(row["sistema"]).strip()
        if not sistema:
            continue

        out[sistema] = parse_float(row["factor_perdidas"])

    if not out:
        raise ValueError(f"Factores de pérdidas vacíos: {path}")

    return out


def parse_datetime_flexible(value: Any) -> datetime:
    text = str(value).strip()

    if not text:
        raise ValueError("Fecha_Medicion vacía.")

    try:
        return datetime.fromisoformat(text.replace("Z", ""))
    except ValueError:
        pass

    formats = [
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%d-%m-%Y",
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%Y/%m/%d",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue

    raise ValueError(f"No se pudo parsear Fecha_Medicion: {value}")


def interval_metadata(fecha_medicion: Any, cuarto_hora: Any) -> Dict[str, Any]:
    dt = parse_datetime_flexible(fecha_medicion)
    qh = parse_optional_int(cuarto_hora)

    if qh not in {1, 2, 3, 4}:
        if dt.minute in {0, 15, 30, 45}:
            qh = (dt.minute // 15) + 1
        else:
            qh = 1

    if dt.minute == 0 and qh in {2, 3, 4}:
        dt = dt + timedelta(minutes=(qh - 1) * 15)

    dt = dt.replace(second=0, microsecond=0)
    hora = ((dt.day - 1) * 24) + dt.hour + 1

    return {
        "fecha": dt.strftime("%Y-%m-%d"),
        "hora": hora,
        "cuarto_hora": qh,
        "timestamp_intervalo": dt.isoformat(timespec="minutes"),
    }


def quarter_intervals_in_month(year: int, month: int) -> List[Dict[str, Any]]:
    dt = datetime(year, month, 1, 0, 0)

    if month == 12:
        dt_end = datetime(year + 1, 1, 1, 0, 0)
    else:
        dt_end = datetime(year, month + 1, 1, 0, 0)

    out: List[Dict[str, Any]] = []

    while dt < dt_end:
        qh = (dt.minute // 15) + 1
        hora = ((dt.day - 1) * 24) + dt.hour + 1

        out.append(
            {
                "fecha": dt.strftime("%Y-%m-%d"),
                "hora": hora,
                "cuarto_hora": qh,
                "timestamp_intervalo": dt.isoformat(timespec="minutes"),
            }
        )

        dt += timedelta(minutes=15)

    return out


def cge_restriction_applies(metodo_asignacion: str) -> bool:
    return normalize_code(metodo_asignacion) == "DIRECTO"


def missing_row(
    *,
    motivo: str,
    row: Dict[str, Any],
    zone_code: str,
    metadata: Optional[Dict[str, Any]] = None,
    barra_fr: str = "",
    sistema: str = "",
    barra_pc: str = "",
    detalle: str = "",
) -> Dict[str, Any]:
    if metadata is None:
        try:
            metadata = interval_metadata(row.get("fecha_medicion", ""), row.get("cuarto_de_hora", ""))
        except Exception:
            metadata = {
                "fecha": "",
                "hora": "",
                "cuarto_hora": row.get("cuarto_de_hora", ""),
                "timestamp_intervalo": "",
            }

    return {
        "motivo": motivo,
        "zona": zone_code,
        "nombre_barra_retiro": str(row.get("nombre_barra", "")).strip(),
        "tension_retiro": str(row.get("tension", "")).strip(),
        "clave": str(row.get("clave", "")).strip(),
        "fecha": metadata.get("fecha", ""),
        "hora": metadata.get("hora", ""),
        "cuarto_hora": metadata.get("cuarto_hora", ""),
        "timestamp_intervalo": metadata.get("timestamp_intervalo", ""),
        "fecha_medicion_original": str(row.get("fecha_medicion", "")).strip(),
        "Nombre_Corto": str(row.get("nombre_corto", "")).strip(),
        "barra_fr": barra_fr,
        "sistema": sistema,
        "barra_pto_compra": barra_pc,
        "Barra_Pto_Compra": barra_pc,
        "detalle": detalle,
    }


def build_energy_to_purchase_15min(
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
) -> Tuple[
    List[Dict[str, Any]],
    List[Dict[str, Any]],
    List[Dict[str, Any]],
    Dict[Tuple[str, str], float],
    Dict[Tuple[str, str], int],
    Dict[str, Any],
]:
    input_rows = load_csv_as_dicts_normalized(input_zone_path, delimiter=delimiter, encoding=encoding)
    available = set(input_rows[0].keys()) if input_rows else set()

    required = {
        "nombre_barra",
        "tension",
        "clave",
        "cuarto_de_hora",
        "fecha_medicion",
        "descripcion",
        "medida_3",
        "nombre_corto",
    }
    require_columns(available, required, source_name=input_zone_path.name)

    energy_acc: Dict[Tuple[str, str], float] = defaultdict(float)
    count_acc: Dict[Tuple[str, str], int] = defaultdict(int)

    audit_rows: List[Dict[str, Any]] = []
    adjustments_rows: List[Dict[str, Any]] = []
    missing_rows: List[Dict[str, Any]] = []

    missing_counter: Counter[str] = Counter()
    bars_with_energy: set[Tuple[str, str]] = set()
    purchase_points_with_energy: set[str] = set()

    rows_input = 0
    rows_audit = 0
    cge_adjusted_rows = 0
    energy_retiro_kwh_total = 0.0
    energy_pto_compra_kwh_total = 0.0

    for row in input_rows:
        rows_input += 1

        try:
            meta_interval = interval_metadata(row.get("fecha_medicion", ""), row.get("cuarto_de_hora", ""))
        except Exception as exc:
            missing_rows.append(
                missing_row(
                    motivo="FECHA_O_CUARTO_HORA_INVALIDO",
                    row=row,
                    zone_code=zone_code,
                    detalle=str(exc),
                )
            )
            missing_counter["FECHA_O_CUARTO_HORA_INVALIDO"] += 1
            continue

        nombre_barra = str(row["nombre_barra"]).strip()
        tension = normalize_tension(row["tension"])
        clave = str(row["clave"]).strip()
        descripcion = str(row.get("descripcion", "")).strip()
        nombre_corto = str(row["nombre_corto"]).strip()
        nombre_corto_norm = normalize_owner(nombre_corto)

        if nombre_corto_norm not in owners_map:
            missing_rows.append(
                missing_row(
                    motivo="NOMBRE_CORTO_NO_EXISTE_EN_MAESTRO",
                    row=row,
                    zone_code=zone_code,
                    metadata=meta_interval,
                )
            )
            missing_counter["NOMBRE_CORTO_NO_EXISTE_EN_MAESTRO"] += 1
            continue

        meta_owner = owners_map[nombre_corto_norm]
        owner_zone = str(meta_owner["zona_licitacion"]).strip().upper()

        if owner_zone != zone_code:
            raise ValueError(
                f"Nombre_Corto {nombre_corto} viene en archivo {zone_code}, "
                f"pero el maestro dice {owner_zone}."
            )

        factor_dx = factors_dx.get(nombre_corto_norm)

        if factor_dx is None:
            missing_rows.append(
                missing_row(
                    motivo="SIN_FACTOR_DX",
                    row=row,
                    zone_code=zone_code,
                    metadata=meta_interval,
                )
            )
            missing_counter["SIN_FACTOR_DX"] += 1
            continue

        factor_asignacion_file = parse_float(row.get("factor_licitacion_2025_02", factor_dx))

        if not math.isclose(factor_asignacion_file, factor_dx, rel_tol=0.0, abs_tol=1e-9):
            LOGGER.warning(
                "Factor DX difiere entre archivo asignado y factores oficiales | %s | archivo=%s | oficial=%s",
                nombre_corto,
                factor_asignacion_file,
                factor_dx,
            )

        dict_key = (normalize_barra(nombre_barra), tension)
        barra_fr = barra_dict.get(dict_key)

        if not barra_fr:
            missing_rows.append(
                missing_row(
                    motivo="SIN_DICCIONARIO_BARRA_FR",
                    row=row,
                    zone_code=zone_code,
                    metadata=meta_interval,
                )
            )
            missing_counter["SIN_DICCIONARIO_BARRA_FR"] += 1
            continue

        if barra_fr not in fr_map:
            missing_rows.append(
                missing_row(
                    motivo="SIN_FACTORES_FR",
                    row=row,
                    zone_code=zone_code,
                    metadata=meta_interval,
                    barra_fr=barra_fr,
                )
            )
            missing_counter["SIN_FACTORES_FR"] += 1
            continue

        sistema = str(fr_map[barra_fr]["sistema"]).strip()
        factor_perdidas = factor_perdidas_map.get(sistema)

        if factor_perdidas is None:
            raise ValueError(f"No existe factor de pérdidas para sistema {sistema}")

        valid_entries: List[Tuple[str, float]] = []

        for barra_pc, fr in fr_map[barra_fr]["entries"]:
            if barra_pc not in puntos_compra_validos:
                missing_rows.append(
                    missing_row(
                        motivo="BARRA_PTO_COMPRA_FUERA_CATALOGO",
                        row=row,
                        zone_code=zone_code,
                        metadata=meta_interval,
                        barra_fr=barra_fr,
                        sistema=sistema,
                        barra_pc=barra_pc,
                    )
                )
                missing_counter["BARRA_PTO_COMPRA_FUERA_CATALOGO"] += 1
                continue

            valid_entries.append((barra_pc, float(fr)))

        if not valid_entries:
            missing_counter["SIN_ENTRADAS_FR_VALIDAS"] += 1
            continue

        ajuste_cge_aplicado = False
        motivo_ajuste = ""

        metodo_asignacion = normalize_code(
            row.get("metodo_asignacion", meta_owner["metodo_asignacion"])
        )

        if cge_restriction_applies(metodo_asignacion):
            permitidas = restricciones_cge.get(zone_code, set())

            if not permitidas:
                raise ValueError(f"No hay restricciones CGE cargadas para zona {zone_code}")

            fr_habilitado_sum = sum(fr for barra_pc, fr in valid_entries if barra_pc in permitidas)

            if fr_habilitado_sum <= EPS:
                missing_rows.append(
                    missing_row(
                        motivo="FR_CGE_SIN_BARRAS_PERMITIDAS",
                        row=row,
                        zone_code=zone_code,
                        metadata=meta_interval,
                        barra_fr=barra_fr,
                        sistema=sistema,
                        detalle=f"permitidas={sorted(permitidas)}",
                    )
                )
                missing_counter["FR_CGE_SIN_BARRAS_PERMITIDAS"] += 1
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
            cge_adjusted_rows += 1

            adjustments_rows.append(
                {
                    **meta_interval,
                    "zona": zone_code,
                    "nombre_barra_retiro": nombre_barra,
                    "tension_retiro": tension,
                    "clave": clave,
                    "fecha_medicion_original": str(row["fecha_medicion"]).strip(),
                    "Nombre_Corto": nombre_corto,
                    "barra_fr": barra_fr,
                    "sistema": sistema,
                    "suma_fr_original": f"{sum(fr for _, fr in valid_entries):.12f}",
                    "suma_fr_habilitada": f"{fr_habilitado_sum:.12f}",
                    "suma_fr_ajustada": f"{sum(fr_adj for _, _, fr_adj in adjusted_entries):.12f}",
                }
            )
        else:
            adjusted_entries = [(barra_pc, fr, fr) for barra_pc, fr in valid_entries]

        suma_fr_final = sum(fr_adj for _, _, fr_adj in adjusted_entries)

        if not math.isclose(suma_fr_final, 1.0, rel_tol=0.0, abs_tol=1e-6):
            missing_rows.append(
                missing_row(
                    motivo="SUMA_FR_FINAL_DISTINTA_DE_1",
                    row=row,
                    zone_code=zone_code,
                    metadata=meta_interval,
                    barra_fr=barra_fr,
                    sistema=sistema,
                    detalle=f"suma_fr_final={suma_fr_final:.12f}",
                )
            )
            missing_counter["SUMA_FR_FINAL_DISTINTA_DE_1"] += 1
            continue

        energia_retiro_kwh = parse_float(row["medida_3"])
        energia_retiro_original_kwh = parse_float(row.get("medida_3_original", row["medida_3"]))

        energy_retiro_kwh_total += energia_retiro_kwh
        bars_with_energy.add((nombre_barra, tension))

        for barra_pc, fr_original, fr_ajustado in adjusted_entries:
            if fr_ajustado <= EPS:
                continue

            energia_pto_compra_kwh = energia_retiro_kwh * fr_ajustado * factor_perdidas
            key = (barra_pc, str(meta_interval["timestamp_intervalo"]))

            energy_acc[key] += energia_pto_compra_kwh
            count_acc[key] += 1

            rows_audit += 1
            energy_pto_compra_kwh_total += energia_pto_compra_kwh
            purchase_points_with_energy.add(barra_pc)

            audit_rows.append(
                {
                    **meta_interval,
                    "zona": zone_code,
                    "nombre_barra_retiro": nombre_barra,
                    "tension_retiro": tension,
                    "clave": clave,
                    "fecha_medicion_original": str(row["fecha_medicion"]).strip(),
                    "descripcion": descripcion,
                    "Nombre_Corto": nombre_corto,
                    "metodo_asignacion": metodo_asignacion,
                    "barra_fr": barra_fr,
                    "sistema_fr": sistema,
                    "barra_pto_compra": barra_pc,
                    "Barra_Pto_Compra": barra_pc,
                    "energia_retiro_kwh": f"{energia_retiro_kwh:.12f}",
                    "energia_retiro_original_kwh": f"{energia_retiro_original_kwh:.12f}",
                    "factor_asignacion": f"{factor_dx:.12f}",
                    "fr": f"{fr_ajustado:.12f}",
                    "fr_original": f"{fr_original:.12f}",
                    "fr_ajustado": f"{fr_ajustado:.12f}",
                    "factor_perdidas": f"{factor_perdidas:.12f}",
                    "energia_pto_compra_kwh": f"{energia_pto_compra_kwh:.12f}",
                    "ajuste_cge_aplicado": "SI" if ajuste_cge_aplicado else "NO",
                    "motivo_ajuste": motivo_ajuste,
                    "sign_convention": "mantiene_signo_balance_kwh",
                }
            )

    metrics = {
        "rows_input": rows_input,
        "rows_audit": rows_audit,
        "rows_missing": len(missing_rows),
        "rows_adjustments": len(adjustments_rows),
        "energy_retiro_kwh": energy_retiro_kwh_total,
        "energy_pto_compra_kwh": energy_pto_compra_kwh_total,
        "cge_adjusted_rows": cge_adjusted_rows,
        "bars_with_energy": len(bars_with_energy),
        "purchase_points_with_energy": len(purchase_points_with_energy),
        "missing_by_reason": dict(sorted(missing_counter.items())),
    }

    return audit_rows, adjustments_rows, missing_rows, dict(energy_acc), dict(count_acc), metrics


def build_final_zone_rows(
    *,
    energy_acc: Dict[Tuple[str, str], float],
    count_acc: Dict[Tuple[str, str], int],
    zone_code: str,
    year: int,
    month: int,
) -> List[Dict[str, Any]]:
    purchase_points = {
        barra_pc
        for (barra_pc, _timestamp), energy in energy_acc.items()
        if abs(energy) > EPS
    }

    intervals = quarter_intervals_in_month(year, month)
    rows: List[Dict[str, Any]] = []

    for barra_pc in sorted(purchase_points):
        for interval in intervals:
            timestamp = str(interval["timestamp_intervalo"])
            key = (barra_pc, timestamp)
            energy = energy_acc.get(key, 0.0)

            rows.append(
                {
                    "fecha": interval["fecha"],
                    "hora": interval["hora"],
                    "cuarto_hora": interval["cuarto_hora"],
                    "timestamp_intervalo": timestamp,
                    "zona": zone_code,
                    "barra_pto_compra": barra_pc,
                    "Barra_Pto_Compra": barra_pc,
                    "energia_pto_compra_kwh": f"{energy:.12f}",
                    "medida_3": f"{energy:.12f}",
                    "source_rows_count": count_acc.get(key, 0),
                    "sign_convention": "mantiene_signo_balance_kwh",
                }
            )

    return rows


def summarize_zone(
    *,
    zone_code: str,
    final_rows: List[Dict[str, Any]],
    audit_rows: List[Dict[str, Any]],
    adjustments_rows: List[Dict[str, Any]],
    missing_rows: List[Dict[str, Any]],
    metrics: Dict[str, Any],
) -> Dict[str, Any]:
    energy_values = [parse_float(row["energia_pto_compra_kwh"]) for row in final_rows]

    return {
        "zona": zone_code,
        "filas_output": len(final_rows),
        "filas_auditoria": len(audit_rows),
        "ajustes_cge": len(adjustments_rows),
        "incidencias": len(missing_rows),
        "barras_pto_compra": len({row["barra_pto_compra"] for row in final_rows}),
        "energia_pto_compra_kwh_total": sum(energy_values),
        "energia_pto_compra_kwh_min": min(energy_values) if energy_values else None,
        "energia_pto_compra_kwh_max": max(energy_values) if energy_values else None,
        "metrics_processing": metrics,
    }


def union_fieldnames(base_fields: List[str], rows: List[Dict[str, Any]]) -> List[str]:
    fields = list(base_fields)
    existing = set(fields)

    for row in rows:
        for key in row.keys():
            if key not in existing:
                fields.append(key)
                existing.add(key)

    return fields


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Construye energía equivalente en punto de compra con granularidad 15min "
            "para DVC Licitación 2025/02."
        )
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--periodo", type=str, help="Periodo YYYY-MM o YYYYMM.")
    group.add_argument("--yymm", type=str, help="Periodo YYMM.")

    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Ruta config JSON. Default: <repo>/config/dvc_pto_compra.json",
    )
    parser.add_argument("--log-level", type=str, default="INFO", help="DEBUG, INFO, WARNING, ERROR.")

    return parser


def main() -> None:
    args = build_arg_parser().parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    periodo_input = args.yymm.strip() if args.yymm else args.periodo.strip()
    yyyymm, _yymm, year, month = period_ids(periodo_input)
    semester_id = semester_id_from_year_month(year, month)

    repo_root = find_project_root(Path(__file__).resolve().parent)

    cfg_path = (
        Path(args.config).resolve()
        if args.config
        else (repo_root / "config" / "dvc_pto_compra.json").resolve()
    )
    cfg = load_json(cfg_path)

    paths_cfg = cfg.get("paths") or {}

    processed_dir = resolve_path(repo_root, str(paths_cfg.get("processed_dir", "data/processed")))
    staging_dir = resolve_path(repo_root, str(paths_cfg.get("staging_dir", "data/staging")))
    inputs_master_dir = resolve_path(repo_root, str(paths_cfg.get("inputs_master_dir", "inputs/master")))
    inputs_semester_dir = resolve_path(repo_root, str(paths_cfg.get("inputs_semester_dir", "inputs/semester")))
    inputs_annual_dir = resolve_path(repo_root, str(paths_cfg.get("inputs_annual_dir", "inputs/annual")))

    input_cfg = cfg.get("input") or {}
    domain_subdir = str(input_cfg.get("domain_subdir", "dvc")).strip()

    retiros_15min_stage_subdir = str(
        input_cfg.get("retiros_asignados_15min_stage_subdir", "retiros_asignados_15min")
    ).strip()
    retiros_15min_z2_name = str(
        input_cfg.get("retiros_15min_z2_filename_template", "retiros_asignados_15min__z2__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    retiros_15min_z3_name = str(
        input_cfg.get("retiros_15min_z3_filename_template", "retiros_asignados_15min__z3__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)

    factors_stage_subdir = str(input_cfg.get("factors_stage_subdir", "asignacion")).strip()
    factors_name = str(
        input_cfg.get("factors_filename_template", "factores_asignacion_dx__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)

    owners_master_subdir = str(input_cfg.get("owners_master_subdir", "dvc")).strip()
    owners_master_filename = str(
        input_cfg.get("owners_master_filename", "propietarios_objetivo_licitacion_2025_02.csv")
    ).strip()

    semester_dvc_subdir = str(input_cfg.get("semester_dvc_subdir", "dvc")).strip()
    barra_dict_name = str(
        input_cfg.get("barra_dict_filename_template", "diccionario_barras_retiro_fr__{semester_id}.csv")
    ).format(semester_id=semester_id)
    puntos_compra_name = str(
        input_cfg.get("puntos_compra_filename_template", "puntos_compra_licitacion_2025_02__{semester_id}.csv")
    ).format(semester_id=semester_id)

    annual_dvc_subdir = str(input_cfg.get("annual_dvc_subdir", "dvc")).strip()
    restricciones_name = str(
        input_cfg.get("restricciones_cge_filename_template", "restricciones_puntos_compra_cge__{year}.csv")
    ).format(year=year)

    delimiter = str(input_cfg.get("delimiter", ";"))
    encoding = str(input_cfg.get("encoding", "utf-8"))

    output_cfg = cfg.get("output") or {}
    reference_stage_subdir = str(output_cfg.get("reference_stage_subdir", "reference")).strip()
    pto_compra_15min_stage_subdir = str(
        output_cfg.get("pto_compra_15min_stage_subdir", "pto_compra_15min")
    ).strip()

    fr_normalized_name = str(
        output_cfg.get("fr_normalized_filename_template", "fr_normalizados__{semester_id}.csv")
    ).format(semester_id=semester_id)
    perdidas_name = str(
        output_cfg.get("perdidas_filename_template", "factores_perdidas__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)

    z2_out_name = str(
        output_cfg.get("z2_15min_filename_template", "energia_pto_compra_15min__z2__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    z3_out_name = str(
        output_cfg.get("z3_15min_filename_template", "energia_pto_compra_15min__z3__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    audit_name = str(
        output_cfg.get("audit_15min_filename_template", "energia_pto_compra_15min__{yyyymm}__detalle_auditoria.csv")
    ).format(yyyymm=yyyymm)
    fr_adjust_name = str(
        output_cfg.get("fr_adjustments_15min_filename_template", "energia_pto_compra_15min__{yyyymm}__fr_ajustados_cge.csv")
    ).format(yyyymm=yyyymm)
    missing_name = str(
        output_cfg.get("missing_fr_15min_filename_template", "energia_pto_compra_15min__{yyyymm}__barras_retiro_sin_fr.csv")
    ).format(yyyymm=yyyymm)
    summary_name = str(
        output_cfg.get("summary_15min_filename_template", "energia_pto_compra_15min__{yyyymm}__resumen.json")
    ).format(yyyymm=yyyymm)
    manifest_name = str(
        output_cfg.get("manifest_15min_filename_template", "energia_pto_compra_15min__{yyyymm}__manifest.json")
    ).format(yyyymm=yyyymm)

    owners_path = (inputs_master_dir / owners_master_subdir / owners_master_filename).resolve()
    factors_dx_path = (processed_dir / yyyymm / domain_subdir / factors_stage_subdir / factors_name).resolve()
    retiros_z2_path = (
        processed_dir / yyyymm / domain_subdir / retiros_15min_stage_subdir / retiros_15min_z2_name
    ).resolve()
    retiros_z3_path = (
        processed_dir / yyyymm / domain_subdir / retiros_15min_stage_subdir / retiros_15min_z3_name
    ).resolve()
    barra_dict_path = (
        inputs_semester_dir
        / semester_id
        / semester_dvc_subdir
        / "diccionario_barras_retiro"
        / barra_dict_name
    ).resolve()
    puntos_compra_path = (
        inputs_semester_dir
        / semester_id
        / semester_dvc_subdir
        / "puntos_compra"
        / puntos_compra_name
    ).resolve()
    restricciones_cge_path = (
        inputs_annual_dir
        / str(year)
        / annual_dvc_subdir
        / "restricciones_cge"
        / restricciones_name
    ).resolve()
    fr_normalized_path = (
        staging_dir / yyyymm / "dvc" / reference_stage_subdir / fr_normalized_name
    ).resolve()
    perdidas_path = (
        staging_dir / yyyymm / "dvc" / reference_stage_subdir / perdidas_name
    ).resolve()

    LOGGER.info("Maestro propietarios: %s", owners_path)
    LOGGER.info("Factores DX: %s", factors_dx_path)
    LOGGER.info("Retiros asignados 15min Z2: %s", retiros_z2_path)
    LOGGER.info("Retiros asignados 15min Z3: %s", retiros_z3_path)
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

    out_dir = (processed_dir / yyyymm / domain_subdir / pto_compra_15min_stage_subdir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    audit_z2, adjustments_z2, missing_z2, acc_z2, count_z2, metrics_z2 = build_energy_to_purchase_15min(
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

    audit_z3, adjustments_z3, missing_z3, acc_z3, count_z3, metrics_z3 = build_energy_to_purchase_15min(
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

    rows_z2 = build_final_zone_rows(
        energy_acc=acc_z2,
        count_acc=count_z2,
        zone_code="Z2",
        year=year,
        month=month,
    )
    rows_z3 = build_final_zone_rows(
        energy_acc=acc_z3,
        count_acc=count_z3,
        zone_code="Z3",
        year=year,
        month=month,
    )

    audit_all = audit_z2 + audit_z3
    adjustments_all = adjustments_z2 + adjustments_z3
    missing_all = missing_z2 + missing_z3

    z2_out_path = out_dir / z2_out_name
    z3_out_path = out_dir / z3_out_name
    audit_out_path = out_dir / audit_name
    fr_adjust_out_path = out_dir / fr_adjust_name
    missing_out_path = out_dir / missing_name
    summary_out_path = out_dir / summary_name
    manifest_out_path = out_dir / manifest_name

    write_csv(z2_out_path, FINAL_OUTPUT_FIELDS, rows_z2, delimiter=delimiter)
    write_csv(z3_out_path, FINAL_OUTPUT_FIELDS, rows_z3, delimiter=delimiter)
    write_csv(audit_out_path, AUDIT_FIELDS, audit_all, delimiter=delimiter)
    write_csv(fr_adjust_out_path, FR_ADJUST_FIELDS, adjustments_all, delimiter=delimiter)

    missing_fields = union_fieldnames(MISSING_BASE_FIELDS, missing_all)
    write_csv(missing_out_path, missing_fields, missing_all, delimiter=delimiter)

    summary_z2 = summarize_zone(
        zone_code="Z2",
        final_rows=rows_z2,
        audit_rows=audit_z2,
        adjustments_rows=adjustments_z2,
        missing_rows=missing_z2,
        metrics=metrics_z2,
    )
    summary_z3 = summarize_zone(
        zone_code="Z3",
        final_rows=rows_z3,
        audit_rows=audit_z3,
        adjustments_rows=adjustments_z3,
        missing_rows=missing_z3,
        metrics=metrics_z3,
    )

    summary = {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "semester_id": semester_id,
        "methodology": {
            "status": "productive",
            "script_role": "energia_punto_compra_quinceminutal",
            "source_granularity": "15min",
            "output_granularity": "15min",
            "aggregation": "solo_agregacion_entre_retiros_hacia_mismo_punto_compra_e_intervalo",
            "productive_for_v0_2_0": True,
            "sign_convention": SIGN_CONVENTION,
            "note": (
                "Este paso mantiene granularidad quinceminutal. Aplica FR, restricciones CGE "
                "y factor de pérdidas mensual sobre retiros ya asignados a Licitación 2025/02. "
                "No consolida a hora."
            ),
        },
        "metrics": {
            "filas_output_z2": len(rows_z2),
            "filas_output_z3": len(rows_z3),
            "filas_auditoria": len(audit_all),
            "ajustes_cge": len(adjustments_all),
            "incidencias": len(missing_all),
            "barras_pto_compra_z2": summary_z2["barras_pto_compra"],
            "barras_pto_compra_z3": summary_z3["barras_pto_compra"],
            "energia_pto_compra_kwh_total_z2": summary_z2["energia_pto_compra_kwh_total"],
            "energia_pto_compra_kwh_total_z3": summary_z3["energia_pto_compra_kwh_total"],
            "energia_pto_compra_kwh_total": (
                summary_z2["energia_pto_compra_kwh_total"]
                + summary_z3["energia_pto_compra_kwh_total"]
            ),
        },
        "by_zone": {
            "Z2": summary_z2,
            "Z3": summary_z3,
        },
    }

    summary_out_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "semester_id": semester_id,
        "methodology": summary["methodology"],
        "inputs": {
            "config": str(cfg_path),
            "retiros_asignados_15min_z2": str(retiros_z2_path),
            "retiros_asignados_15min_z3": str(retiros_z3_path),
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
            "manifest": str(manifest_out_path),
        },
        "schema": {
            "final_output_fields": FINAL_OUTPUT_FIELDS,
            "audit_fields": AUDIT_FIELDS,
            "fr_adjustment_fields": FR_ADJUST_FIELDS,
            "missing_base_fields": MISSING_BASE_FIELDS,
        },
        "metrics": summary["metrics"],
    }

    manifest_out_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    LOGGER.info("Energía en punto de compra 15min OK")
    LOGGER.info("Archivo Z2: %s", z2_out_path)
    LOGGER.info("Archivo Z3: %s", z3_out_path)
    LOGGER.info("Auditoría: %s", audit_out_path)
    LOGGER.info("FR ajustados CGE: %s", fr_adjust_out_path)
    LOGGER.info("Incidencias FR: %s", missing_out_path)
    LOGGER.info("Resumen: %s", summary_out_path)
    LOGGER.info("Manifest: %s", manifest_out_path)
    LOGGER.info("Métricas: %s", summary["metrics"])


if __name__ == "__main__":
    main()