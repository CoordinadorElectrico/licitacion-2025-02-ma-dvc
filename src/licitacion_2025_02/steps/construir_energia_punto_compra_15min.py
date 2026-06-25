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
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set, Tuple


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
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "intervalo_operacional",
    "timestamp_referencia",
    "timestamp_referencia_ambigua",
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
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "intervalo_operacional",
    "timestamp_referencia",
    "timestamp_referencia_ambigua",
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
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "intervalo_operacional",
    "timestamp_referencia",
    "timestamp_referencia_ambigua",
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
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "intervalo_operacional",
    "timestamp_referencia",
    "timestamp_referencia_ambigua",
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
        number = float(text)
    except ValueError:
        return None

    if not number.is_integer():
        return None

    return int(number)


def parse_required_int(value: Any, *, field_name: str) -> int:
    number = parse_optional_int(value)

    if number is None:
        raise ValueError(f"{field_name} inválido o vacío: {value!r}")

    return number


def normalize_bool_si(value: Any) -> str:
    text = str(value).strip().upper()
    return "SI" if text in {"SI", "SÍ", "TRUE", "1", "YES"} else "NO"


def open_text_file(path: Path, encoding: str):
    if not path.exists():
        raise FileNotFoundError(f"No existe archivo: {path}")

    return path.open("r", encoding=csv_encoding(encoding), errors="replace", newline="")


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


def normalized_row_from_raw(
    raw_row: Mapping[str, Any],
    norm_map: Mapping[str, str],
) -> Dict[str, str]:
    row: Dict[str, str] = {}

    for normalized_key, original_key in norm_map.items():
        value = raw_row.get(original_key, "")
        row[normalized_key] = "" if value is None else str(value).strip()

    return row


def iter_csv_normalized(
    path: Path,
    *,
    delimiter: str,
    encoding: str,
):
    with open_text_file(path, encoding) as file:
        reader = csv.DictReader(file, delimiter=delimiter)

        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado: {path}")

        norm_map = {normalize_header(header): header for header in reader.fieldnames}

        for raw_row in reader:
            yield normalized_row_from_raw(raw_row, norm_map)


def load_csv_as_dicts_normalized(
    path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = list(
        iter_csv_normalized(path, delimiter=delimiter, encoding=encoding)
    )

    if not rows:
        LOGGER.warning("Archivo sin filas de datos: %s", path)

    return rows


def write_csv(
    path: Path,
    fieldnames: List[str],
    rows: Iterable[Dict[str, Any]],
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


def tmp_path_for(path: Path) -> Path:
    return path.with_name(path.name + ".tmp")


def cleanup_tmp(paths: Iterable[Optional[Path]]) -> None:
    for path in paths:
        if path is None:
            continue

        try:
            if path.exists():
                path.unlink()
        except OSError:
            LOGGER.warning("No se pudo eliminar temporal: %s", path)


def replace_tmp(tmp_path: Path, final_path: Path) -> None:
    final_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path.replace(final_path)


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

        zona = str(row["zona_licitacion"]).strip().upper()

        if zona not in {"Z2", "Z3"}:
            raise ValueError(
                f"Zona de licitación no reconocida en maestro para "
                f"{row.get('nombre_corto')}: {zona}"
            )

        out[key] = {
            "nombre_corto": str(row["nombre_corto"]).strip(),
            "zona_licitacion": zona,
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


def load_calendar_config(repo_root: Path) -> Tuple[Optional[Path], Dict[str, Any]]:
    path = (repo_root / "config" / "calendario_operacional.json").resolve()

    if not path.exists():
        LOGGER.warning("No existe config calendario operacional: %s", path)
        return None, {}

    return path, load_json(path)


def expected_profile_for_period(
    calendar_cfg: Mapping[str, Any],
    yyyymm: str,
) -> Optional[Dict[str, Any]]:
    profiles = calendar_cfg.get("expected_month_profiles", {})

    if not isinstance(profiles, Mapping):
        return None

    profile = profiles.get(yyyymm)

    if not isinstance(profile, Mapping):
        return None

    return dict(profile)


def cge_restriction_applies(metodo_asignacion: str) -> bool:
    return normalize_code(metodo_asignacion) == "DIRECTO"


def interval_meta_from_row(row: Mapping[str, Any]) -> Dict[str, Any]:
    fecha_operacional = str(row.get("fecha_operacional", "")).strip()
    hora_operacional = parse_required_int(
        row.get("hora_operacional", ""),
        field_name="hora_operacional",
    )
    cuarto_hora = parse_required_int(
        row.get("cuarto_hora", ""),
        field_name="cuarto_hora",
    )

    if not fecha_operacional:
        raise ValueError("fecha_operacional vacía.")

    fecha_compacta = str(row.get("fecha", "")).strip() or fecha_operacional.replace("-", "")
    intervalo_operacional = str(row.get("intervalo_operacional", "")).strip()

    if not intervalo_operacional:
        intervalo_operacional = f"{fecha_compacta}_{hora_operacional:02d}_{cuarto_hora}"

    hora_mes_operacional = parse_optional_int(row.get("hora_mes_operacional", ""))
    hora_legacy = str(row.get("hora", "")).strip()

    if not hora_legacy and hora_mes_operacional is not None:
        hora_legacy = str(hora_mes_operacional)

    timestamp_referencia = str(
        row.get("timestamp_referencia", row.get("timestamp_intervalo", ""))
    ).strip()
    timestamp_ambigua = normalize_bool_si(row.get("timestamp_referencia_ambigua", ""))

    return {
        "fecha": fecha_compacta,
        "hora": hora_legacy,
        "cuarto_hora": cuarto_hora,
        "timestamp_intervalo": str(row.get("timestamp_intervalo", timestamp_referencia)).strip(),
        "fecha_operacional": fecha_operacional,
        "hora_operacional": hora_operacional,
        "hora_mes_operacional": hora_mes_operacional if hora_mes_operacional is not None else "",
        "intervalo_operacional": intervalo_operacional,
        "timestamp_referencia": timestamp_referencia,
        "timestamp_referencia_ambigua": timestamp_ambigua,
    }


def interval_sort_key(meta: Mapping[str, Any]) -> Tuple[str, int, int, str]:
    return (
        str(meta.get("fecha_operacional", "")),
        int(meta.get("hora_operacional", 0)),
        int(meta.get("cuarto_hora", 0)),
        str(meta.get("intervalo_operacional", "")),
    )


def missing_row(
    *,
    motivo: str,
    row: Mapping[str, Any],
    zone_code: str,
    metadata: Optional[Mapping[str, Any]] = None,
    barra_fr: str = "",
    sistema: str = "",
    barra_pc: str = "",
    detalle: str = "",
) -> Dict[str, Any]:
    metadata = metadata or {}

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
        "fecha_operacional": metadata.get("fecha_operacional", ""),
        "hora_operacional": metadata.get("hora_operacional", ""),
        "hora_mes_operacional": metadata.get("hora_mes_operacional", ""),
        "intervalo_operacional": metadata.get("intervalo_operacional", ""),
        "timestamp_referencia": metadata.get("timestamp_referencia", ""),
        "timestamp_referencia_ambigua": metadata.get("timestamp_referencia_ambigua", ""),
        "fecha_medicion_original": str(row.get("fecha_medicion", "")).strip(),
        "Nombre_Corto": str(row.get("nombre_corto", "")).strip(),
        "barra_fr": barra_fr,
        "sistema": sistema,
        "barra_pto_compra": barra_pc,
        "Barra_Pto_Compra": barra_pc,
        "detalle": detalle,
    }


def calendar_metrics_from_interval_metas(
    interval_metas: Iterable[Mapping[str, Any]],
    *,
    scope_name: str,
    expected_profile: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    interval_by_key: Dict[str, Mapping[str, Any]] = {}

    for meta in interval_metas:
        key = str(meta.get("intervalo_operacional", "")).strip()
        if key:
            interval_by_key[key] = meta

    hours_by_day: Dict[str, Set[int]] = defaultdict(set)
    quarters_by_hour: Dict[Tuple[str, int], Set[int]] = defaultdict(set)

    for meta in interval_by_key.values():
        day = str(meta["fecha_operacional"])
        hour = int(meta["hora_operacional"])
        quarter = int(meta["cuarto_hora"])

        hours_by_day[day].add(hour)
        quarters_by_hour[(day, hour)].add(quarter)

    day_profiles: List[Dict[str, Any]] = []
    day_profile_counts: Counter[str] = Counter()
    day_hour_distribution: Counter[str] = Counter()
    missing_quarter_count = 0

    for day in sorted(hours_by_day):
        hours = sorted(hours_by_day[day])
        hour_count = len(hours)

        if hour_count == 23:
            profile = "23h_day"
        elif hour_count == 24:
            profile = "24h_day"
        elif hour_count == 25:
            profile = "25h_day"
        else:
            profile = "non_standard_day"

        day_profile_counts[profile] += 1
        day_hour_distribution[str(hour_count)] += 1

        day_missing = 0
        interval_count = 0

        for hour in hours:
            quarters = quarters_by_hour[(day, hour)]
            interval_count += len(quarters)
            day_missing += len({1, 2, 3, 4} - quarters)

        missing_quarter_count += day_missing

        day_profiles.append(
            {
                "fecha_operacional": day,
                "operational_hours": hours,
                "operational_hour_count": hour_count,
                "interval_count": interval_count,
                "missing_quarter_count": day_missing,
                "profile": profile,
            }
        )

    unique_hours = sum(len(hours) for hours in hours_by_day.values())

    metrics = {
        "scope_name": scope_name,
        "calendar_model": "operational_calendar",
        "primary_interval_key": "intervalo_operacional",
        "timestamp_policy": "auxiliary_only",
        "unique_operational_hours": unique_hours,
        "unique_operational_15min_intervals": len(interval_by_key),
        "day_count": len(hours_by_day),
        "day_profile_counts": dict(sorted(day_profile_counts.items())),
        "day_hour_distribution": dict(sorted(day_hour_distribution.items())),
        "missing_quarter_count": missing_quarter_count,
        "has_23h_day": day_profile_counts.get("23h_day", 0) > 0,
        "has_25h_day": day_profile_counts.get("25h_day", 0) > 0,
        "day_profiles": day_profiles,
    }

    if expected_profile:
        metrics["expected_month_profile"] = dict(expected_profile)

        expected_hours = expected_profile.get("expected_operational_hours")
        expected_intervals = (
            expected_profile.get("expected_15min_intervals_per_zone")
            or expected_profile.get("expected_15min_intervals")
        )

        metrics["expected_operational_hours_match"] = (
            expected_hours is None or unique_hours == int(expected_hours)
        )
        metrics["expected_15min_intervals_match"] = (
            expected_intervals is None or len(interval_by_key) == int(expected_intervals)
        )

    issues = calendar_issues(metrics)
    metrics["validation_issues"] = issues

    return metrics


def calendar_issues(metrics: Mapping[str, Any]) -> List[Dict[str, Any]]:
    issues: List[Dict[str, Any]] = []
    expected = metrics.get("expected_month_profile")

    if isinstance(expected, Mapping):
        expected_hours = expected.get("expected_operational_hours")
        expected_intervals = (
            expected.get("expected_15min_intervals_per_zone")
            or expected.get("expected_15min_intervals")
        )

        if expected_hours is not None and int(metrics["unique_operational_hours"]) != int(expected_hours):
            issues.append(
                {
                    "severity": "ERROR",
                    "code": "EXPECTED_OPERATIONAL_HOUR_COUNT_MISMATCH",
                    "message": (
                        f"Horas operacionales observadas={metrics['unique_operational_hours']} "
                        f"esperadas={expected_hours}."
                    ),
                }
            )

        if (
            expected_intervals is not None
            and int(metrics["unique_operational_15min_intervals"]) != int(expected_intervals)
        ):
            issues.append(
                {
                    "severity": "ERROR",
                    "code": "EXPECTED_15MIN_INTERVAL_COUNT_MISMATCH",
                    "message": (
                        f"Intervalos 15min observados={metrics['unique_operational_15min_intervals']} "
                        f"esperados={expected_intervals}."
                    ),
                }
            )

    if int(metrics.get("missing_quarter_count", 0)) > 0:
        issues.append(
            {
                "severity": "ERROR",
                "code": "MISSING_QUARTERS",
                "message": f"Faltan cuartos de hora: {metrics['missing_quarter_count']}.",
            }
        )

    return issues


def raise_if_critical(issues: Iterable[Mapping[str, Any]]) -> None:
    critical = [
        issue
        for issue in issues
        if str(issue.get("severity", "")).upper() in {"ERROR", "CRITICAL"}
    ]

    if critical:
        details = "; ".join(str(issue.get("message", issue)) for issue in critical)
        raise ValueError(f"Validación de calendario operacional fallida: {details}")


def process_zone_streaming(
    input_zone_path: Path,
    zone_code: str,
    *,
    audit_writer: csv.DictWriter,
    adjustments_writer: csv.DictWriter,
    missing_writer: csv.DictWriter,
    owners_map: Dict[str, Dict[str, str]],
    factors_dx: Dict[str, float],
    barra_dict: Dict[Tuple[str, str], str],
    fr_map: Dict[str, Dict[str, Any]],
    puntos_compra_validos: Set[str],
    restricciones_cge: Dict[str, Set[str]],
    factor_perdidas_map: Dict[str, float],
    expected_profile: Optional[Dict[str, Any]],
    delimiter: str = ";",
    encoding: str = "utf-8",
    log_every: int = 1_000_000,
) -> Dict[str, Any]:
    required = {
        "nombre_barra",
        "tension",
        "clave",
        "descripcion",
        "medida_3",
        "nombre_corto",
        "fecha_operacional",
        "hora_operacional",
        "cuarto_hora",
        "intervalo_operacional",
    }

    energy_acc: Dict[Tuple[str, str], float] = defaultdict(float)
    count_acc: Dict[Tuple[str, str], int] = defaultdict(int)
    observed_intervals: Dict[str, Dict[str, Any]] = {}

    missing_counter: Counter[str] = Counter()

    rows_input = 0
    rows_valid_operational_interval = 0
    rows_invalid_operational_interval = 0
    rows_audit = 0
    rows_missing = 0
    rows_adjustments = 0
    cge_adjusted_rows = 0

    energy_retiro_kwh_total = 0.0
    energy_pto_compra_kwh_total = 0.0

    bars_with_energy: Set[Tuple[str, str]] = set()
    purchase_points_with_energy: Set[str] = set()

    LOGGER.info("Procesando %s: %s", zone_code, input_zone_path)

    with open_text_file(input_zone_path, encoding) as file:
        reader = csv.DictReader(file, delimiter=delimiter)

        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado: {input_zone_path}")

        norm_map = {normalize_header(header): header for header in reader.fieldnames}
        available = set(norm_map.keys())
        require_columns(available, required, source_name=input_zone_path.name)

        for raw_row in reader:
            rows_input += 1

            if log_every > 0 and rows_input % log_every == 0:
                LOGGER.info("Procesadas %s filas %s...", f"{rows_input:,}", zone_code)

            row = normalized_row_from_raw(raw_row, norm_map)

            try:
                meta_interval = interval_meta_from_row(row)
            except Exception as exc:
                rows_invalid_operational_interval += 1
                rows_missing += 1
                missing_counter["INTERVALO_OPERACIONAL_INVALIDO"] += 1
                missing_writer.writerow(
                    missing_row(
                        motivo="INTERVALO_OPERACIONAL_INVALIDO",
                        row=row,
                        zone_code=zone_code,
                        detalle=str(exc),
                    )
                )
                continue

            rows_valid_operational_interval += 1
            observed_intervals[str(meta_interval["intervalo_operacional"])] = meta_interval

            nombre_barra = str(row["nombre_barra"]).strip()
            tension = normalize_tension(row["tension"])
            clave = str(row["clave"]).strip()
            descripcion = str(row.get("descripcion", "")).strip()
            nombre_corto = str(row["nombre_corto"]).strip()
            nombre_corto_norm = normalize_owner(nombre_corto)

            if not nombre_corto_norm:
                rows_missing += 1
                missing_counter["NOMBRE_CORTO_VACIO"] += 1
                missing_writer.writerow(
                    missing_row(
                        motivo="NOMBRE_CORTO_VACIO",
                        row=row,
                        zone_code=zone_code,
                        metadata=meta_interval,
                    )
                )
                continue

            if nombre_corto_norm not in owners_map:
                rows_missing += 1
                missing_counter["NOMBRE_CORTO_NO_EXISTE_EN_MAESTRO"] += 1
                missing_writer.writerow(
                    missing_row(
                        motivo="NOMBRE_CORTO_NO_EXISTE_EN_MAESTRO",
                        row=row,
                        zone_code=zone_code,
                        metadata=meta_interval,
                    )
                )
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
                rows_missing += 1
                missing_counter["SIN_FACTOR_DX"] += 1
                missing_writer.writerow(
                    missing_row(
                        motivo="SIN_FACTOR_DX",
                        row=row,
                        zone_code=zone_code,
                        metadata=meta_interval,
                    )
                )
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
                rows_missing += 1
                missing_counter["SIN_DICCIONARIO_BARRA_FR"] += 1
                missing_writer.writerow(
                    missing_row(
                        motivo="SIN_DICCIONARIO_BARRA_FR",
                        row=row,
                        zone_code=zone_code,
                        metadata=meta_interval,
                    )
                )
                continue

            if barra_fr not in fr_map:
                rows_missing += 1
                missing_counter["SIN_FACTORES_FR"] += 1
                missing_writer.writerow(
                    missing_row(
                        motivo="SIN_FACTORES_FR",
                        row=row,
                        zone_code=zone_code,
                        metadata=meta_interval,
                        barra_fr=barra_fr,
                    )
                )
                continue

            sistema = str(fr_map[barra_fr]["sistema"]).strip()
            factor_perdidas = factor_perdidas_map.get(sistema)

            if factor_perdidas is None:
                raise ValueError(f"No existe factor de pérdidas para sistema {sistema}")

            valid_entries: List[Tuple[str, float]] = []

            for barra_pc, fr in fr_map[barra_fr]["entries"]:
                if barra_pc not in puntos_compra_validos:
                    rows_missing += 1
                    missing_counter["BARRA_PTO_COMPRA_FUERA_CATALOGO"] += 1
                    missing_writer.writerow(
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
                    continue

                valid_entries.append((barra_pc, float(fr)))

            if not valid_entries:
                rows_missing += 1
                missing_counter["SIN_ENTRADAS_FR_VALIDAS"] += 1
                missing_writer.writerow(
                    missing_row(
                        motivo="SIN_ENTRADAS_FR_VALIDAS",
                        row=row,
                        zone_code=zone_code,
                        metadata=meta_interval,
                        barra_fr=barra_fr,
                        sistema=sistema,
                    )
                )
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

                fr_habilitado_sum = sum(
                    fr for barra_pc, fr in valid_entries if barra_pc in permitidas
                )

                if fr_habilitado_sum <= EPS:
                    rows_missing += 1
                    missing_counter["FR_CGE_SIN_BARRAS_PERMITIDAS"] += 1
                    missing_writer.writerow(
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
                rows_adjustments += 1

                adjustments_writer.writerow(
                    {
                        **meta_interval,
                        "zona": zone_code,
                        "nombre_barra_retiro": nombre_barra,
                        "tension_retiro": tension,
                        "clave": clave,
                        "fecha_medicion_original": str(row.get("fecha_medicion", "")).strip(),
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
                rows_missing += 1
                missing_counter["SUMA_FR_FINAL_DISTINTA_DE_1"] += 1
                missing_writer.writerow(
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
                continue

            try:
                energia_retiro_kwh = parse_float(row["medida_3"])
                energia_retiro_original_kwh = parse_float(
                    row.get("medida_3_original", row["medida_3"])
                )
            except ValueError as exc:
                rows_missing += 1
                missing_counter["MEDIDA_3_NO_NUMERICA"] += 1
                missing_writer.writerow(
                    missing_row(
                        motivo="MEDIDA_3_NO_NUMERICA",
                        row=row,
                        zone_code=zone_code,
                        metadata=meta_interval,
                        barra_fr=barra_fr,
                        sistema=sistema,
                        detalle=str(exc),
                    )
                )
                continue

            energy_retiro_kwh_total += energia_retiro_kwh
            bars_with_energy.add((nombre_barra, tension))

            for barra_pc, fr_original, fr_ajustado in adjusted_entries:
                if fr_ajustado <= EPS:
                    continue

                energia_pto_compra_kwh = energia_retiro_kwh * fr_ajustado * factor_perdidas
                key = (barra_pc, str(meta_interval["intervalo_operacional"]))

                energy_acc[key] += energia_pto_compra_kwh
                count_acc[key] += 1

                rows_audit += 1
                energy_pto_compra_kwh_total += energia_pto_compra_kwh
                purchase_points_with_energy.add(barra_pc)

                audit_writer.writerow(
                    {
                        **meta_interval,
                        "zona": zone_code,
                        "nombre_barra_retiro": nombre_barra,
                        "tension_retiro": tension,
                        "clave": clave,
                        "fecha_medicion_original": str(row.get("fecha_medicion", "")).strip(),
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

    calendar_metrics_input = calendar_metrics_from_interval_metas(
        observed_intervals.values(),
        scope_name=f"input_retiros_asignados_15min_{zone_code}",
        expected_profile=expected_profile,
    )
    raise_if_critical(calendar_metrics_input["validation_issues"])

    LOGGER.info(
        "%s OK | filas=%s | audit=%s | missing=%s | intervalos=%s | horas=%s",
        zone_code,
        f"{rows_input:,}",
        f"{rows_audit:,}",
        f"{rows_missing:,}",
        calendar_metrics_input["unique_operational_15min_intervals"],
        calendar_metrics_input["unique_operational_hours"],
    )

    return {
        "zone_code": zone_code,
        "energy_acc": dict(energy_acc),
        "count_acc": dict(count_acc),
        "observed_intervals": dict(observed_intervals),
        "metrics_processing": {
            "rows_input": rows_input,
            "rows_valid_operational_interval": rows_valid_operational_interval,
            "rows_invalid_operational_interval": rows_invalid_operational_interval,
            "rows_audit": rows_audit,
            "rows_missing": rows_missing,
            "rows_adjustments": rows_adjustments,
            "energy_retiro_kwh": energy_retiro_kwh_total,
            "energy_pto_compra_kwh": energy_pto_compra_kwh_total,
            "cge_adjusted_rows": cge_adjusted_rows,
            "bars_with_energy": len(bars_with_energy),
            "purchase_points_with_energy": len(purchase_points_with_energy),
            "missing_by_reason": dict(sorted(missing_counter.items())),
            "operational_calendar_input": calendar_metrics_input,
        },
    }


def write_final_zone_output(
    path: Path,
    *,
    energy_acc: Dict[Tuple[str, str], float],
    count_acc: Dict[Tuple[str, str], int],
    zone_code: str,
    observed_intervals: Dict[str, Dict[str, Any]],
    expected_profile: Optional[Dict[str, Any]],
    delimiter: str = ";",
) -> Dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)

    purchase_points = {
        barra_pc
        for (barra_pc, _intervalo_operacional), energy in energy_acc.items()
        if abs(energy) > EPS
    }

    sorted_intervals = sorted(observed_intervals.values(), key=interval_sort_key)

    rows_output = 0
    energy_total = 0.0
    energy_min: Optional[float] = None
    energy_max: Optional[float] = None

    seen_keys: Set[Tuple[str, str, str]] = set()

    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=FINAL_OUTPUT_FIELDS,
            delimiter=delimiter,
            extrasaction="ignore",
        )
        writer.writeheader()

        for barra_pc in sorted(purchase_points):
            for meta_interval in sorted_intervals:
                intervalo_operacional = str(meta_interval["intervalo_operacional"])
                key = (barra_pc, intervalo_operacional)
                duplicate_key = (zone_code, barra_pc, intervalo_operacional)

                if duplicate_key in seen_keys:
                    raise ValueError(
                        "Duplicado en salida final por zona/barra_pto_compra/"
                        f"intervalo_operacional: {duplicate_key}"
                    )
                seen_keys.add(duplicate_key)

                energy = energy_acc.get(key, 0.0)
                energy_total += energy
                energy_min = energy if energy_min is None else min(energy_min, energy)
                energy_max = energy if energy_max is None else max(energy_max, energy)
                rows_output += 1

                writer.writerow(
                    {
                        **meta_interval,
                        "zona": zone_code,
                        "barra_pto_compra": barra_pc,
                        "Barra_Pto_Compra": barra_pc,
                        "energia_pto_compra_kwh": f"{energy:.12f}",
                        "medida_3": f"{energy:.12f}",
                        "source_rows_count": count_acc.get(key, 0),
                        "sign_convention": "mantiene_signo_balance_kwh",
                    }
                )

    calendar_metrics_output = calendar_metrics_from_interval_metas(
        observed_intervals.values(),
        scope_name=f"output_energia_pto_compra_15min_{zone_code}",
        expected_profile=expected_profile,
    )
    raise_if_critical(calendar_metrics_output["validation_issues"])

    return {
        "zona": zone_code,
        "filas_output": rows_output,
        "barras_pto_compra": len(purchase_points),
        "energia_pto_compra_kwh_total": energy_total,
        "energia_pto_compra_kwh_min": energy_min,
        "energia_pto_compra_kwh_max": energy_max,
        "operational_calendar_output": calendar_metrics_output,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Construye energía equivalente en punto de compra con granularidad 15min "
            "para DVC Licitación 2025/02 usando calendario operacional."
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

    calendar_cfg_path, calendar_cfg = load_calendar_config(repo_root)
    expected_profile = expected_profile_for_period(calendar_cfg, yyyymm) if calendar_cfg else None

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
    LOGGER.info("Calendario operacional: %s", calendar_cfg_path)

    owners_map = load_master_owners(owners_path, delimiter=delimiter, encoding=encoding)
    factors_dx = load_factors_dx(factors_dx_path, delimiter=delimiter, encoding=encoding)
    barra_dict = load_barra_dict(barra_dict_path, delimiter=delimiter, encoding=encoding)
    puntos_compra_validos = load_puntos_compra_validos(puntos_compra_path, delimiter=delimiter, encoding=encoding)
    restricciones_cge = load_restricciones_cge(restricciones_cge_path, delimiter=delimiter, encoding=encoding)
    fr_map = load_fr_normalized(fr_normalized_path, delimiter=delimiter, encoding=encoding)
    factor_perdidas_map = load_factor_perdidas(perdidas_path, delimiter=delimiter, encoding=encoding)

    out_dir = (processed_dir / yyyymm / domain_subdir / pto_compra_15min_stage_subdir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    z2_out_path = out_dir / z2_out_name
    z3_out_path = out_dir / z3_out_name
    audit_out_path = out_dir / audit_name
    fr_adjust_out_path = out_dir / fr_adjust_name
    missing_out_path = out_dir / missing_name
    summary_out_path = out_dir / summary_name
    manifest_out_path = out_dir / manifest_name

    z2_tmp_path = tmp_path_for(z2_out_path)
    z3_tmp_path = tmp_path_for(z3_out_path)
    audit_tmp_path = tmp_path_for(audit_out_path)
    fr_adjust_tmp_path = tmp_path_for(fr_adjust_out_path)
    missing_tmp_path = tmp_path_for(missing_out_path)
    summary_tmp_path = tmp_path_for(summary_out_path)
    manifest_tmp_path = tmp_path_for(manifest_out_path)

    tmp_paths = [
        z2_tmp_path,
        z3_tmp_path,
        audit_tmp_path,
        fr_adjust_tmp_path,
        missing_tmp_path,
        summary_tmp_path,
        manifest_tmp_path,
    ]

    try:
        with audit_tmp_path.open("w", encoding="utf-8", newline="") as audit_file, \
            fr_adjust_tmp_path.open("w", encoding="utf-8", newline="") as fr_adjust_file, \
            missing_tmp_path.open("w", encoding="utf-8", newline="") as missing_file:

            audit_writer = csv.DictWriter(
                audit_file,
                fieldnames=AUDIT_FIELDS,
                delimiter=delimiter,
                extrasaction="ignore",
            )
            adjustments_writer = csv.DictWriter(
                fr_adjust_file,
                fieldnames=FR_ADJUST_FIELDS,
                delimiter=delimiter,
                extrasaction="ignore",
            )
            missing_writer = csv.DictWriter(
                missing_file,
                fieldnames=MISSING_BASE_FIELDS,
                delimiter=delimiter,
                extrasaction="ignore",
            )

            audit_writer.writeheader()
            adjustments_writer.writeheader()
            missing_writer.writeheader()

            result_z2 = process_zone_streaming(
                retiros_z2_path,
                "Z2",
                audit_writer=audit_writer,
                adjustments_writer=adjustments_writer,
                missing_writer=missing_writer,
                owners_map=owners_map,
                factors_dx=factors_dx,
                barra_dict=barra_dict,
                fr_map=fr_map,
                puntos_compra_validos=puntos_compra_validos,
                restricciones_cge=restricciones_cge,
                factor_perdidas_map=factor_perdidas_map,
                expected_profile=expected_profile,
                delimiter=delimiter,
                encoding=encoding,
            )

            result_z3 = process_zone_streaming(
                retiros_z3_path,
                "Z3",
                audit_writer=audit_writer,
                adjustments_writer=adjustments_writer,
                missing_writer=missing_writer,
                owners_map=owners_map,
                factors_dx=factors_dx,
                barra_dict=barra_dict,
                fr_map=fr_map,
                puntos_compra_validos=puntos_compra_validos,
                restricciones_cge=restricciones_cge,
                factor_perdidas_map=factor_perdidas_map,
                expected_profile=expected_profile,
                delimiter=delimiter,
                encoding=encoding,
            )

        summary_z2 = write_final_zone_output(
            z2_tmp_path,
            energy_acc=result_z2["energy_acc"],
            count_acc=result_z2["count_acc"],
            zone_code="Z2",
            observed_intervals=result_z2["observed_intervals"],
            expected_profile=expected_profile,
            delimiter=delimiter,
        )
        summary_z3 = write_final_zone_output(
            z3_tmp_path,
            energy_acc=result_z3["energy_acc"],
            count_acc=result_z3["count_acc"],
            zone_code="Z3",
            observed_intervals=result_z3["observed_intervals"],
            expected_profile=expected_profile,
            delimiter=delimiter,
        )

        summary_z2["filas_auditoria"] = result_z2["metrics_processing"]["rows_audit"]
        summary_z2["ajustes_cge"] = result_z2["metrics_processing"]["rows_adjustments"]
        summary_z2["incidencias"] = result_z2["metrics_processing"]["rows_missing"]
        summary_z2["metrics_processing"] = result_z2["metrics_processing"]

        summary_z3["filas_auditoria"] = result_z3["metrics_processing"]["rows_audit"]
        summary_z3["ajustes_cge"] = result_z3["metrics_processing"]["rows_adjustments"]
        summary_z3["incidencias"] = result_z3["metrics_processing"]["rows_missing"]
        summary_z3["metrics_processing"] = result_z3["metrics_processing"]

        filas_auditoria = (
            result_z2["metrics_processing"]["rows_audit"]
            + result_z3["metrics_processing"]["rows_audit"]
        )
        ajustes_cge = (
            result_z2["metrics_processing"]["rows_adjustments"]
            + result_z3["metrics_processing"]["rows_adjustments"]
        )
        incidencias = (
            result_z2["metrics_processing"]["rows_missing"]
            + result_z3["metrics_processing"]["rows_missing"]
        )

        summary = {
            "created_at_utc": _utc_now_iso(),
            "yyyymm": yyyymm,
            "semester_id": semester_id,
            "methodology": {
                "status": "productive",
                "script_role": "energia_punto_compra_quinceminutal",
                "methodology_id": "ma_dvc_15min_valoriza_luego_agrega",
                "methodology_extension_id": "calendario_operacional_v0_3_0",
                "source_granularity": "15min",
                "output_granularity": "15min",
                "calendar_model": "operational_calendar",
                "primary_interval_key": "intervalo_operacional",
                "join_key": [
                    "barra_pto_compra",
                    "intervalo_operacional",
                ],
                "aggregation": (
                    "solo_agregacion_entre_retiros_hacia_mismo_punto_compra_"
                    "e_intervalo_operacional"
                ),
                "productive_for_v0_3_0": True,
                "timestamp_policy": {
                    "timestamp_intervalo": "auxiliary_only",
                    "timestamp_is_primary_key": False,
                    "rule": "No se usa timestamp calendario como clave primaria de cruce o agregacion.",
                },
                "sign_convention": SIGN_CONVENTION,
                "note": (
                    "Este paso mantiene granularidad quinceminutal operacional. Aplica FR, "
                    "restricciones CGE y factor de pérdidas mensual sobre retiros ya asignados "
                    "a Licitación 2025/02. No consolida a hora y no colapsa hora 25 contra "
                    "la hora 1 del día siguiente."
                ),
            },
            "metrics": {
                "filas_output_z2": summary_z2["filas_output"],
                "filas_output_z3": summary_z3["filas_output"],
                "filas_auditoria": filas_auditoria,
                "ajustes_cge": ajustes_cge,
                "incidencias": incidencias,
                "barras_pto_compra_z2": summary_z2["barras_pto_compra"],
                "barras_pto_compra_z3": summary_z3["barras_pto_compra"],
                "energia_pto_compra_kwh_total_z2": summary_z2["energia_pto_compra_kwh_total"],
                "energia_pto_compra_kwh_total_z3": summary_z3["energia_pto_compra_kwh_total"],
                "energia_pto_compra_kwh_total": (
                    summary_z2["energia_pto_compra_kwh_total"]
                    + summary_z3["energia_pto_compra_kwh_total"]
                ),
                "operational_hours_z2": summary_z2["operational_calendar_output"]["unique_operational_hours"],
                "operational_hours_z3": summary_z3["operational_calendar_output"]["unique_operational_hours"],
                "operational_intervals_z2": summary_z2["operational_calendar_output"]["unique_operational_15min_intervals"],
                "operational_intervals_z3": summary_z3["operational_calendar_output"]["unique_operational_15min_intervals"],
                "day_hour_distribution_z2": summary_z2["operational_calendar_output"]["day_hour_distribution"],
                "day_hour_distribution_z3": summary_z3["operational_calendar_output"]["day_hour_distribution"],
            },
            "by_zone": {
                "Z2": summary_z2,
                "Z3": summary_z3,
            },
        }

        summary_tmp_path.write_text(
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
                "calendar_config": str(calendar_cfg_path) if calendar_cfg_path else None,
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
            "operational_calendar": {
                "enabled": True,
                "expected_month_profile": expected_profile,
                "z2": summary_z2["operational_calendar_output"],
                "z3": summary_z3["operational_calendar_output"],
            },
            "metrics": summary["metrics"],
        }

        manifest_tmp_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        replace_tmp(z2_tmp_path, z2_out_path)
        replace_tmp(z3_tmp_path, z3_out_path)
        replace_tmp(audit_tmp_path, audit_out_path)
        replace_tmp(fr_adjust_tmp_path, fr_adjust_out_path)
        replace_tmp(missing_tmp_path, missing_out_path)
        replace_tmp(summary_tmp_path, summary_out_path)
        replace_tmp(manifest_tmp_path, manifest_out_path)

        LOGGER.info("Energía en punto de compra 15min OK")
        LOGGER.info("Archivo Z2: %s", z2_out_path)
        LOGGER.info("Archivo Z3: %s", z3_out_path)
        LOGGER.info("Auditoría: %s", audit_out_path)
        LOGGER.info("FR ajustados CGE: %s", fr_adjust_out_path)
        LOGGER.info("Incidencias FR: %s", missing_out_path)
        LOGGER.info("Resumen: %s", summary_out_path)
        LOGGER.info("Manifest: %s", manifest_out_path)
        LOGGER.info("Métricas: %s", summary["metrics"])

    except Exception:
        cleanup_tmp(tmp_paths)
        raise


if __name__ == "__main__":
    main()