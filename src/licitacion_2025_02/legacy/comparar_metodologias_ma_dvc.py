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
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


LOGGER = logging.getLogger("comparar_metodologias_ma_dvc")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")

EPS = 1e-9

BASELINE_METHOD = "v0.1.0_horaria_legacy"
NEW_METHOD = "v0.3.0_15min_valoriza_luego_agrega_calendario_operacional"

HourKey = Tuple[str, int]

COMPARISON_FIELDS = [
    "fecha",
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "hora",
    "fecha_hora",
    "timestamp_referencia_hora",
    "timestamp_referencia_ambigua",
    "legacy_missing",
    "nuevo_missing",
    "legacy_energia_z2_mwh",
    "legacy_energia_z3_mwh",
    "legacy_energia_total_mwh",
    "legacy_dvc_z2_usd",
    "legacy_dvc_z3_usd",
    "legacy_dvc_total_usd",
    "nuevo_energia_z2_mwh",
    "nuevo_energia_z3_mwh",
    "nuevo_energia_total_mwh",
    "nuevo_dvc_z2_usd",
    "nuevo_dvc_z3_usd",
    "nuevo_dvc_total_usd",
    "delta_dvc_z2_usd",
    "delta_dvc_z3_usd",
    "delta_dvc_total_usd",
    "abs_delta_dvc_total_usd",
    "pct_delta_dvc_total",
    "mai_legacy_z2_usd_mwh",
    "mai_legacy_z3_usd_mwh",
    "mai_eq_nuevo_z2_usd_mwh",
    "mai_eq_nuevo_z3_usd_mwh",
    "zero_energy_z2",
    "zero_energy_z3",
    "metodologia_baseline",
    "metodologia_nueva",
]

ZONE_FIELDS = [
    "zona",
    "legacy_dvc_usd",
    "nuevo_dvc_usd",
    "delta_dvc_usd",
    "abs_delta_dvc_usd",
    "pct_delta_dvc",
    "legacy_energia_mwh",
    "nuevo_energia_mwh",
    "delta_energia_mwh",
]

DAY_FIELDS = [
    "fecha",
    "operational_hour_count",
    "day_profile",
    "legacy_dvc_z2_usd",
    "legacy_dvc_z3_usd",
    "legacy_dvc_total_usd",
    "nuevo_dvc_z2_usd",
    "nuevo_dvc_z3_usd",
    "nuevo_dvc_total_usd",
    "delta_dvc_z2_usd",
    "delta_dvc_z3_usd",
    "delta_dvc_total_usd",
    "abs_delta_dvc_total_usd",
]

MA_COMPARISON_FIELDS = [
    "fecha",
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "hora",
    "fecha_hora",
    "zona",
    "mai_legacy_usd_mwh",
    "mai_eq_nuevo_usd_mwh",
    "delta_mai_usd_mwh",
    "abs_delta_mai_usd_mwh",
]

BAND_DIAGNOSTIC_FIELDS = [
    "fecha",
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "hora",
    "zona",
    "cmg_q1",
    "cmg_q2",
    "cmg_q3",
    "cmg_q4",
    "banda_q1",
    "banda_q2",
    "banda_q3",
    "banda_q4",
    "mai_q1",
    "mai_q2",
    "mai_q3",
    "mai_q4",
    "cmg_promedio_legacy",
    "mai_legacy",
    "mai_eq_nuevo",
    "dvc_legacy",
    "dvc_nuevo",
    "delta_dvc",
    "bandas_distintas",
    "cambio_banda_intrahora",
    "cuartos_observados",
]

CALENDAR_DIAGNOSTIC_FIELDS = [
    "scope_name",
    "unique_operational_hours",
    "unique_operational_15min_intervals",
    "day_count",
    "day_hour_distribution",
    "day_profile_counts",
    "missing_quarter_count",
    "expected_operational_hours",
    "expected_15min_intervals",
    "validation_status",
    "validation_issues",
]

VALIDATION_FIELDS = [
    "categoria",
    "validacion",
    "resultado",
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

    data = json.loads(text)

    if not isinstance(data, dict):
        raise ValueError(f"El JSON debe tener un objeto raíz: {path}")

    return data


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


def normalize_header(value: Any) -> str:
    text = str(value).replace("\ufeff", "").strip()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text


def csv_encoding(encoding: str) -> str:
    normalized = encoding.lower().replace("_", "-")
    return "utf-8-sig" if normalized == "utf-8" else encoding


def parse_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default

    if isinstance(value, (int, float)):
        return float(value)

    text = str(value).strip()
    if text == "":
        return default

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


def parse_datetime_flexible(value: Any) -> datetime:
    text = str(value).strip()

    if not text:
        raise ValueError("Fecha/timestamp vacío.")

    try:
        return datetime.fromisoformat(text.replace("Z", "").replace("T", " "))
    except ValueError:
        pass

    formats = [
        "%Y%m%d",
        "%d%m%Y",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue

    raise ValueError(f"No se pudo parsear fecha/timestamp: {value}")


def parse_date_flexible(value: Any) -> date:
    dt = parse_datetime_flexible(value)
    return dt.date()


def month_start(year: int, month: int) -> datetime:
    return datetime(year, month, 1, 0, 0)


def timestamp_reference_hour(fecha_operacional: str, hora_operacional: int) -> Tuple[str, str]:
    if hora_operacional > 24:
        return "", "SI"

    op_date = parse_date_flexible(fecha_operacional)
    dt = datetime(op_date.year, op_date.month, op_date.day) + timedelta(hours=hora_operacional - 1)
    return dt.isoformat(timespec="minutes"), "NO"


def read_csv_normalized(
    path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> List[Dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"No existe archivo CSV: {path}")

    with path.open("r", encoding=csv_encoding(encoding), errors="replace", newline="") as file:
        reader = csv.DictReader(file, delimiter=delimiter)

        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado CSV: {path}")

        norm_map = {normalize_header(header): header for header in reader.fieldnames}
        rows: List[Dict[str, str]] = []

        for row in reader:
            normalized_row: Dict[str, str] = {}

            for norm_key, original_key in norm_map.items():
                value = row.get(original_key, "")
                normalized_row[norm_key] = "" if value is None else str(value).strip()

            rows.append(normalized_row)

    if not rows:
        LOGGER.warning("CSV sin filas: %s", path)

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


def get_first(row: Mapping[str, Any], candidates: Sequence[str], default: Any = "") -> Any:
    for candidate in candidates:
        key = normalize_header(candidate)

        if key in row:
            value = row.get(key)
            if value not in (None, ""):
                return value

    return default


def find_existing(base: Path, candidates: List[str]) -> Optional[Path]:
    for candidate in candidates:
        path = (base / candidate).resolve()
        if path.exists():
            return path
    return None


def require_file(path: Optional[Path], description: str, candidates: List[str]) -> Path:
    if path is not None and path.exists():
        return path

    raise FileNotFoundError(
        f"No se encontró {description}. Rutas probadas:\n"
        + "\n".join(f"  - {candidate}" for candidate in candidates)
    )


def pct_delta(new: float, old: float) -> Any:
    if abs(old) <= EPS:
        return ""
    return (new - old) / old


def percentile(values: List[float], p: float) -> float:
    if not values:
        return 0.0

    sorted_values = sorted(values)

    if len(sorted_values) == 1:
        return sorted_values[0]

    pos = (len(sorted_values) - 1) * p
    lower = int(pos)
    upper = min(lower + 1, len(sorted_values) - 1)
    weight = pos - lower

    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def fmt_float(value: Any, decimals: int = 12) -> str:
    if value == "" or value is None:
        return ""
    return f"{float(value):.{decimals}f}"


def normalize_bool_si(value: Any) -> str:
    text = str(value).strip().upper()
    return "SI" if text in {"SI", "SÍ", "TRUE", "1", "YES"} else "NO"


def infer_hourly_meta(
    row: Mapping[str, Any],
    *,
    year: int,
    month: int,
    source_name: str,
) -> Dict[str, Any]:
    fecha_operacional_raw = get_first(row, ["fecha_operacional"], "")
    hora_operacional_raw = get_first(row, ["hora_operacional"], "")

    if fecha_operacional_raw and hora_operacional_raw:
        fecha_operacional = parse_date_flexible(fecha_operacional_raw).isoformat()
        hora_operacional = parse_optional_int(hora_operacional_raw)

        if hora_operacional is None:
            raise ValueError(f"hora_operacional inválida en {source_name}: {hora_operacional_raw!r}")

        hora_mes = parse_optional_int(get_first(row, ["hora_mes_operacional", "hora"], ""))
        fecha_hora = get_first(
            row,
            ["fecha_hora", "timestamp_referencia_hora", "timestamp_referencia", "timestamp_intervalo"],
            "",
        )
        ts_ambigua = normalize_bool_si(get_first(row, ["timestamp_referencia_ambigua"], ""))

        if not fecha_hora:
            fecha_hora, ts_ambigua = timestamp_reference_hour(fecha_operacional, hora_operacional)

        return {
            "fecha": fecha_operacional,
            "fecha_operacional": fecha_operacional,
            "hora_operacional": int(hora_operacional),
            "hora_mes_operacional": hora_mes,
            "hora": hora_mes,
            "fecha_hora": fecha_hora,
            "timestamp_referencia_hora": fecha_hora,
            "timestamp_referencia_ambigua": ts_ambigua,
        }

    fecha_hora_raw = get_first(
        row,
        ["fecha_hora", "Fecha_Medicion", "fecha_medicion", "timestamp_referencia_hora", "timestamp_intervalo"],
        "",
    )

    if fecha_hora_raw:
        dt = parse_datetime_flexible(fecha_hora_raw).replace(minute=0, second=0, microsecond=0)
        hora_mes = parse_optional_int(get_first(row, ["hora_mes_operacional", "hora"], ""))

        return {
            "fecha": dt.date().isoformat(),
            "fecha_operacional": dt.date().isoformat(),
            "hora_operacional": dt.hour + 1,
            "hora_mes_operacional": hora_mes,
            "hora": hora_mes,
            "fecha_hora": dt.isoformat(timespec="minutes"),
            "timestamp_referencia_hora": dt.isoformat(timespec="minutes"),
            "timestamp_referencia_ambigua": "NO",
        }

    hora_raw = get_first(row, ["hora_mes_operacional", "hora", "Hora"], "")
    hora_mes = parse_optional_int(hora_raw)

    if hora_mes is None:
        raise ValueError(f"Fila sin hora reconocible en {source_name}")

    dt = month_start(year, month) + timedelta(hours=hora_mes - 1)

    return {
        "fecha": dt.date().isoformat(),
        "fecha_operacional": dt.date().isoformat(),
        "hora_operacional": dt.hour + 1,
        "hora_mes_operacional": hora_mes,
        "hora": hora_mes,
        "fecha_hora": dt.isoformat(timespec="minutes"),
        "timestamp_referencia_hora": dt.isoformat(timespec="minutes"),
        "timestamp_referencia_ambigua": "NO",
    }


def infer_15min_meta(
    row: Mapping[str, Any],
    *,
    year: int,
    month: int,
    source_name: str,
) -> Dict[str, Any]:
    fecha_operacional_raw = get_first(row, ["fecha_operacional"], "")
    hora_operacional_raw = get_first(row, ["hora_operacional"], "")
    cuarto_hora_raw = get_first(row, ["cuarto_hora", "Cuarto de Hora", "qh"], "")

    if fecha_operacional_raw and hora_operacional_raw:
        fecha_operacional = parse_date_flexible(fecha_operacional_raw).isoformat()
        hora_operacional = parse_optional_int(hora_operacional_raw)
        cuarto_hora = parse_optional_int(cuarto_hora_raw)

        if hora_operacional is None:
            raise ValueError(f"hora_operacional inválida en {source_name}: {hora_operacional_raw!r}")
        if cuarto_hora not in {1, 2, 3, 4}:
            raise ValueError(f"cuarto_hora inválido en {source_name}: {cuarto_hora_raw!r}")

        intervalo_operacional = get_first(row, ["intervalo_operacional"], "")
        if not intervalo_operacional:
            fecha_compacta = fecha_operacional.replace("-", "")
            intervalo_operacional = f"{fecha_compacta}_{hora_operacional:02d}_{cuarto_hora}"

        timestamp_intervalo = get_first(row, ["timestamp_intervalo", "timestamp_referencia"], "")
        ts_ambigua = normalize_bool_si(get_first(row, ["timestamp_referencia_ambigua"], ""))

        if not timestamp_intervalo:
            timestamp_intervalo, ts_ambigua = timestamp_reference_15min(
                fecha_operacional,
                hora_operacional,
                cuarto_hora,
            )

        hora_mes = parse_optional_int(get_first(row, ["hora_mes_operacional", "hora"], ""))

        return {
            "fecha": fecha_operacional,
            "fecha_operacional": fecha_operacional,
            "hora_operacional": int(hora_operacional),
            "hora_mes_operacional": hora_mes,
            "hora": hora_mes,
            "cuarto_hora": int(cuarto_hora),
            "intervalo_operacional": intervalo_operacional,
            "timestamp_intervalo": timestamp_intervalo,
            "fecha_hora": timestamp_intervalo[:16] if timestamp_intervalo else "",
            "timestamp_referencia_ambigua": ts_ambigua,
        }

    timestamp_raw = get_first(row, ["timestamp_intervalo", "timestamp", "datetime", "Fecha_Medicion", "fecha_medicion"], "")
    if timestamp_raw:
        dt = parse_datetime_flexible(timestamp_raw).replace(second=0, microsecond=0)
        cuarto_hora = (dt.minute // 15) + 1
        hora_mes = parse_optional_int(get_first(row, ["hora"], ""))
        fecha_operacional = dt.date().isoformat()
        hora_operacional = dt.hour + 1
        fecha_compacta = fecha_operacional.replace("-", "")

        return {
            "fecha": fecha_operacional,
            "fecha_operacional": fecha_operacional,
            "hora_operacional": hora_operacional,
            "hora_mes_operacional": hora_mes,
            "hora": hora_mes,
            "cuarto_hora": cuarto_hora,
            "intervalo_operacional": f"{fecha_compacta}_{hora_operacional:02d}_{cuarto_hora}",
            "timestamp_intervalo": dt.isoformat(timespec="minutes"),
            "fecha_hora": dt.replace(minute=0).isoformat(timespec="minutes"),
            "timestamp_referencia_ambigua": "NO",
        }

    raise ValueError(f"No se pudo inferir intervalo 15min en {source_name}")


def timestamp_reference_15min(
    fecha_operacional: str,
    hora_operacional: int,
    cuarto_hora: int,
) -> Tuple[str, str]:
    if hora_operacional > 24:
        return "", "SI"

    op_date = parse_date_flexible(fecha_operacional)
    dt = datetime(op_date.year, op_date.month, op_date.day) + timedelta(
        hours=hora_operacional - 1,
        minutes=(cuarto_hora - 1) * 15,
    )
    return dt.isoformat(timespec="minutes"), "NO"


def calendar_metrics_from_hour_keys(
    keys: Iterable[HourKey],
    *,
    scope_name: str,
    expected_profile: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    hours_by_day: Dict[str, Set[int]] = defaultdict(set)

    for fecha_operacional, hora_operacional in keys:
        hours_by_day[str(fecha_operacional)].add(int(hora_operacional))

    day_profile_counts: Counter[str] = Counter()
    day_hour_distribution: Counter[str] = Counter()
    day_profiles: List[Dict[str, Any]] = []

    for day in sorted(hours_by_day):
        hours = sorted(hours_by_day[day])
        count = len(hours)

        if count == 23:
            profile = "23h_day"
        elif count == 24:
            profile = "24h_day"
        elif count == 25:
            profile = "25h_day"
        else:
            profile = "non_standard_day"

        day_profile_counts[profile] += 1
        day_hour_distribution[str(count)] += 1

        day_profiles.append(
            {
                "fecha_operacional": day,
                "operational_hours": hours,
                "operational_hour_count": count,
                "profile": profile,
            }
        )

    metrics = {
        "scope_name": scope_name,
        "unique_operational_hours": sum(len(v) for v in hours_by_day.values()),
        "unique_operational_15min_intervals": "",
        "day_count": len(hours_by_day),
        "day_hour_distribution": dict(sorted(day_hour_distribution.items())),
        "day_profile_counts": dict(sorted(day_profile_counts.items())),
        "missing_quarter_count": "",
        "day_profiles": day_profiles,
    }

    if expected_profile:
        metrics["expected_month_profile"] = dict(expected_profile)
        expected_hours = expected_profile.get("expected_operational_hours")
        metrics["expected_operational_hours"] = expected_hours
        metrics["expected_15min_intervals"] = (
            expected_profile.get("expected_15min_intervals_per_zone")
            or expected_profile.get("expected_15min_intervals")
        )
        issues = []
        if expected_hours is not None and int(metrics["unique_operational_hours"]) != int(expected_hours):
            issues.append(
                {
                    "severity": "WARNING",
                    "code": "EXPECTED_OPERATIONAL_HOUR_COUNT_MISMATCH",
                    "message": (
                        f"Horas operacionales observadas={metrics['unique_operational_hours']} "
                        f"esperadas={expected_hours}."
                    ),
                }
            )
        metrics["validation_issues"] = issues
    else:
        metrics["expected_month_profile"] = None
        metrics["expected_operational_hours"] = ""
        metrics["expected_15min_intervals"] = ""
        metrics["validation_issues"] = []

    return metrics


def calendar_metrics_from_15min_keys(
    keys: Iterable[Tuple[str, int, int]],
    *,
    scope_name: str,
    expected_profile: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    quarters_by_hour: Dict[HourKey, Set[int]] = defaultdict(set)

    for fecha_operacional, hora_operacional, cuarto_hora in keys:
        quarters_by_hour[(str(fecha_operacional), int(hora_operacional))].add(int(cuarto_hora))

    hour_keys = set(quarters_by_hour.keys())
    base_metrics = calendar_metrics_from_hour_keys(
        hour_keys,
        scope_name=scope_name,
        expected_profile=expected_profile,
    )

    missing_quarter_count = 0
    for hour_key, quarters in quarters_by_hour.items():
        missing_quarter_count += len({1, 2, 3, 4} - quarters)

    base_metrics["unique_operational_15min_intervals"] = sum(len(q) for q in quarters_by_hour.values())
    base_metrics["missing_quarter_count"] = missing_quarter_count

    issues = list(base_metrics.get("validation_issues", []))
    expected_profile_payload = base_metrics.get("expected_month_profile")
    if isinstance(expected_profile_payload, Mapping):
        expected_intervals = (
            expected_profile_payload.get("expected_15min_intervals_per_zone")
            or expected_profile_payload.get("expected_15min_intervals")
        )
        if expected_intervals is not None and int(base_metrics["unique_operational_15min_intervals"]) != int(expected_intervals):
            issues.append(
                {
                    "severity": "WARNING",
                    "code": "EXPECTED_15MIN_INTERVAL_COUNT_MISMATCH",
                    "message": (
                        f"Intervalos 15min observados={base_metrics['unique_operational_15min_intervals']} "
                        f"esperados={expected_intervals}."
                    ),
                }
            )

    if missing_quarter_count > 0:
        issues.append(
            {
                "severity": "WARNING",
                "code": "MISSING_QUARTERS",
                "message": f"Faltan cuartos de hora: {missing_quarter_count}.",
            }
        )

    base_metrics["validation_issues"] = issues

    return base_metrics


def calendar_validation_row(metrics: Mapping[str, Any]) -> Dict[str, Any]:
    issues = list(metrics.get("validation_issues", []))

    return {
        "scope_name": metrics.get("scope_name", ""),
        "unique_operational_hours": metrics.get("unique_operational_hours", ""),
        "unique_operational_15min_intervals": metrics.get("unique_operational_15min_intervals", ""),
        "day_count": metrics.get("day_count", ""),
        "day_hour_distribution": json.dumps(metrics.get("day_hour_distribution", {}), ensure_ascii=False),
        "day_profile_counts": json.dumps(metrics.get("day_profile_counts", {}), ensure_ascii=False),
        "missing_quarter_count": metrics.get("missing_quarter_count", ""),
        "expected_operational_hours": metrics.get("expected_operational_hours", ""),
        "expected_15min_intervals": metrics.get("expected_15min_intervals", ""),
        "validation_status": "OK" if not issues else "WARNING",
        "validation_issues": json.dumps(issues, ensure_ascii=False),
    }


def load_calendar_config(root: Path) -> Tuple[Optional[Path], Dict[str, Any]]:
    candidates = [
        root / "config" / "calendario_operacional.json",
        root.parent / "config" / "calendario_operacional.json",
    ]

    for path in candidates:
        path = path.resolve()
        if path.exists():
            return path, load_json(path)

    return None, {}


def expected_profile_for_period(calendar_cfg: Mapping[str, Any], yyyymm: str) -> Optional[Dict[str, Any]]:
    profiles = calendar_cfg.get("expected_month_profiles", {})
    if isinstance(profiles, Mapping) and isinstance(profiles.get(yyyymm), Mapping):
        return dict(profiles[yyyymm])

    calendar_model = calendar_cfg.get("calendar_model", {})
    if isinstance(calendar_model, Mapping):
        profiles = calendar_model.get("expected_month_profiles", {})
        if isinstance(profiles, Mapping) and isinstance(profiles.get(yyyymm), Mapping):
            return dict(profiles[yyyymm])

    return None


def load_hourly_dvc(
    path: Path,
    *,
    year: int,
    month: int,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Dict[HourKey, Dict[str, Any]]:
    rows = read_csv_normalized(path, delimiter=delimiter, encoding=encoding)
    out: Dict[HourKey, Dict[str, Any]] = {}

    for row in rows:
        meta = infer_hourly_meta(row, year=year, month=month, source_name=str(path))
        key = (str(meta["fecha_operacional"]), int(meta["hora_operacional"]))

        energia_z2 = parse_float(
            get_first(
                row,
                [
                    "energia_eq_z2_mwh",
                    "energia_valorizable_zona2",
                    "energia_valorizable_zona2_mwh",
                    "energia_val_z2_mwh",
                    "energia_z2_mwh",
                ],
            )
        )
        energia_z3 = parse_float(
            get_first(
                row,
                [
                    "energia_eq_z3_mwh",
                    "energia_valorizable_zona3",
                    "energia_valorizable_zona3_mwh",
                    "energia_val_z3_mwh",
                    "energia_z3_mwh",
                ],
            )
        )

        dvc_z2 = parse_float(
            get_first(
                row,
                [
                    "dvc_z2_usd",
                    "DVCi_zona2",
                    "dvci_zona2",
                    "dvc_zona2",
                    "DVC_zona2",
                    "dvc_zona2_usd",
                ],
            )
        )
        dvc_z3 = parse_float(
            get_first(
                row,
                [
                    "dvc_z3_usd",
                    "DVCi_zona3",
                    "dvci_zona3",
                    "dvc_zona3",
                    "DVC_zona3",
                    "dvc_zona3_usd",
                ],
            )
        )

        dvc_total_candidate = get_first(row, ["dvc_total_usd", "DVC_total", "dvc_total"])
        dvc_total = parse_float(dvc_total_candidate) if dvc_total_candidate not in ("", None) else dvc_z2 + dvc_z3

        mai_z2 = get_first(
            row,
            [
                "mai_eq_z2_usd_mwh",
                "MAi_zona2",
                "mai_zona2",
                "mai_z2_usd_mwh",
                "MAi_Z2",
            ],
            "",
        )
        mai_z3 = get_first(
            row,
            [
                "mai_eq_z3_usd_mwh",
                "MAi_zona3",
                "mai_zona3",
                "mai_z3_usd_mwh",
                "MAi_Z3",
            ],
            "",
        )

        if key in out:
            raise ValueError(f"DVC horario duplicado para clave operacional {key}: {path}")

        out[key] = {
            **meta,
            "energia_z2_mwh": energia_z2,
            "energia_z3_mwh": energia_z3,
            "energia_total_mwh": energia_z2 + energia_z3,
            "dvc_z2_usd": dvc_z2,
            "dvc_z3_usd": dvc_z3,
            "dvc_total_usd": dvc_total,
            "mai_z2_usd_mwh": parse_float(mai_z2) if mai_z2 not in ("", None) else "",
            "mai_z3_usd_mwh": parse_float(mai_z3) if mai_z3 not in ("", None) else "",
        }

    return out


def load_mai_legacy_1h(
    path: Optional[Path],
    *,
    zona: str,
    year: int,
    month: int,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Dict[HourKey, Dict[str, Any]]:
    if path is None or not path.exists():
        LOGGER.warning("No se encontró MA legacy 1h para %s. Se continuará con blancos.", zona)
        return {}

    rows = read_csv_normalized(path, delimiter=delimiter, encoding=encoding)
    bucket: Dict[HourKey, List[Dict[str, Any]]] = defaultdict(list)

    for row in rows:
        try:
            meta = infer_hourly_meta(row, year=year, month=month, source_name=str(path))
        except Exception:
            hour = parse_optional_int(get_first(row, ["hora_correlativo", "Hora", "hora"]))
            if hour is None:
                continue
            dt = month_start(year, month) + timedelta(hours=hour - 1)
            meta = {
                "fecha_operacional": dt.date().isoformat(),
                "hora_operacional": dt.hour + 1,
                "hora_mes_operacional": hour,
                "hora": hour,
            }

        key = (str(meta["fecha_operacional"]), int(meta["hora_operacional"]))

        mai = parse_float(get_first(row, ["mai_usd_mwh", "MAi", "mai"]))
        cmg_value = get_first(row, ["cmg_usd_mwh", "CMg", "cmg"], "")
        cmg = parse_float(cmg_value) if cmg_value not in ("", None) else ""
        banda = get_first(row, ["banda_ma", "banda"], "")

        bucket[key].append(
            {
                "mai": mai,
                "cmg": cmg,
                "banda": banda,
                "meta": meta,
            }
        )

    out: Dict[HourKey, Dict[str, Any]] = {}

    for key, values in bucket.items():
        mai_values = [float(item["mai"]) for item in values]
        cmg_values = [float(item["cmg"]) for item in values if item["cmg"] not in ("", None)]
        bandas = [str(item["banda"]) for item in values if str(item["banda"]).strip()]
        meta = values[0]["meta"]

        out[key] = {
            **meta,
            "mai": sum(mai_values) / len(mai_values) if mai_values else "",
            "cmg": sum(cmg_values) / len(cmg_values) if cmg_values else "",
            "banda": bandas[0] if bandas else "",
            "rows": len(values),
        }

    return out


def load_mai_15min(
    path: Path,
    *,
    zona: str,
    year: int,
    month: int,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Dict[HourKey, Dict[int, Dict[str, Any]]]:
    rows = read_csv_normalized(path, delimiter=delimiter, encoding=encoding)

    if not rows:
        raise ValueError(f"MAi 15min sin filas: {path}")

    out: Dict[HourKey, Dict[int, Dict[str, Any]]] = defaultdict(dict)

    for row in rows:
        interval = infer_15min_meta(row, year=year, month=month, source_name=str(path))
        key = (str(interval["fecha_operacional"]), int(interval["hora_operacional"]))
        qh = int(interval["cuarto_hora"])

        if qh in out[key]:
            raise ValueError(f"MAi 15min duplicado para {zona}, key={key}, qh={qh}: {path}")

        out[key][qh] = {
            **interval,
            "cmg": parse_float(get_first(row, ["cmg_usd_mwh", "CMg", "cmg"])),
            "banda": get_first(row, ["banda_ma", "banda"], ""),
            "mai": parse_float(get_first(row, ["mai_usd_mwh", "MAi", "mai"])),
            "zona": zona,
        }

    return dict(out)


def build_comparison_rows(
    *,
    legacy_hourly: Dict[HourKey, Dict[str, Any]],
    new_hourly: Dict[HourKey, Dict[str, Any]],
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    all_keys = sorted(set(legacy_hourly.keys()) | set(new_hourly.keys()), key=lambda item: (item[0], item[1]))
    hora_mes_map = {key: idx for idx, key in enumerate(all_keys, start=1)}

    for key in all_keys:
        fecha_operacional, hora_operacional = key
        legacy = legacy_hourly.get(key, {})
        new = new_hourly.get(key, {})

        fecha_hora, ts_ambigua = timestamp_reference_hour(fecha_operacional, hora_operacional)
        hora_mes = hora_mes_map[key]

        legacy_e_z2 = float(legacy.get("energia_z2_mwh", 0.0))
        legacy_e_z3 = float(legacy.get("energia_z3_mwh", 0.0))
        legacy_d_z2 = float(legacy.get("dvc_z2_usd", 0.0))
        legacy_d_z3 = float(legacy.get("dvc_z3_usd", 0.0))
        legacy_d_total = float(legacy.get("dvc_total_usd", legacy_d_z2 + legacy_d_z3))

        new_e_z2 = float(new.get("energia_z2_mwh", 0.0))
        new_e_z3 = float(new.get("energia_z3_mwh", 0.0))
        new_d_z2 = float(new.get("dvc_z2_usd", 0.0))
        new_d_z3 = float(new.get("dvc_z3_usd", 0.0))
        new_d_total = float(new.get("dvc_total_usd", new_d_z2 + new_d_z3))

        delta_z2 = new_d_z2 - legacy_d_z2
        delta_z3 = new_d_z3 - legacy_d_z3
        delta_total = new_d_total - legacy_d_total

        rows.append(
            {
                "fecha": fecha_operacional,
                "fecha_operacional": fecha_operacional,
                "hora_operacional": hora_operacional,
                "hora_mes_operacional": hora_mes,
                "hora": hora_mes,
                "fecha_hora": fecha_hora,
                "timestamp_referencia_hora": fecha_hora,
                "timestamp_referencia_ambigua": ts_ambigua,
                "legacy_missing": "SI" if key not in legacy_hourly else "NO",
                "nuevo_missing": "SI" if key not in new_hourly else "NO",
                "legacy_energia_z2_mwh": f"{legacy_e_z2:.12f}",
                "legacy_energia_z3_mwh": f"{legacy_e_z3:.12f}",
                "legacy_energia_total_mwh": f"{(legacy_e_z2 + legacy_e_z3):.12f}",
                "legacy_dvc_z2_usd": f"{legacy_d_z2:.12f}",
                "legacy_dvc_z3_usd": f"{legacy_d_z3:.12f}",
                "legacy_dvc_total_usd": f"{legacy_d_total:.12f}",
                "nuevo_energia_z2_mwh": f"{new_e_z2:.12f}",
                "nuevo_energia_z3_mwh": f"{new_e_z3:.12f}",
                "nuevo_energia_total_mwh": f"{(new_e_z2 + new_e_z3):.12f}",
                "nuevo_dvc_z2_usd": f"{new_d_z2:.12f}",
                "nuevo_dvc_z3_usd": f"{new_d_z3:.12f}",
                "nuevo_dvc_total_usd": f"{new_d_total:.12f}",
                "delta_dvc_z2_usd": f"{delta_z2:.12f}",
                "delta_dvc_z3_usd": f"{delta_z3:.12f}",
                "delta_dvc_total_usd": f"{delta_total:.12f}",
                "abs_delta_dvc_total_usd": f"{abs(delta_total):.12f}",
                "pct_delta_dvc_total": fmt_float(pct_delta(new_d_total, legacy_d_total), 12),
                "mai_legacy_z2_usd_mwh": fmt_float(legacy.get("mai_z2_usd_mwh", ""), 12),
                "mai_legacy_z3_usd_mwh": fmt_float(legacy.get("mai_z3_usd_mwh", ""), 12),
                "mai_eq_nuevo_z2_usd_mwh": fmt_float(new.get("mai_z2_usd_mwh", ""), 12),
                "mai_eq_nuevo_z3_usd_mwh": fmt_float(new.get("mai_z3_usd_mwh", ""), 12),
                "zero_energy_z2": "SI" if abs(new_e_z2) <= EPS else "NO",
                "zero_energy_z3": "SI" if abs(new_e_z3) <= EPS else "NO",
                "metodologia_baseline": BASELINE_METHOD,
                "metodologia_nueva": NEW_METHOD,
            }
        )

    return rows


def build_zone_rows(comparison_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    totals = {
        "Z2": {"legacy_dvc": 0.0, "new_dvc": 0.0, "legacy_energy": 0.0, "new_energy": 0.0},
        "Z3": {"legacy_dvc": 0.0, "new_dvc": 0.0, "legacy_energy": 0.0, "new_energy": 0.0},
    }

    for row in comparison_rows:
        totals["Z2"]["legacy_dvc"] += parse_float(row["legacy_dvc_z2_usd"])
        totals["Z2"]["new_dvc"] += parse_float(row["nuevo_dvc_z2_usd"])
        totals["Z2"]["legacy_energy"] += parse_float(row["legacy_energia_z2_mwh"])
        totals["Z2"]["new_energy"] += parse_float(row["nuevo_energia_z2_mwh"])

        totals["Z3"]["legacy_dvc"] += parse_float(row["legacy_dvc_z3_usd"])
        totals["Z3"]["new_dvc"] += parse_float(row["nuevo_dvc_z3_usd"])
        totals["Z3"]["legacy_energy"] += parse_float(row["legacy_energia_z3_mwh"])
        totals["Z3"]["new_energy"] += parse_float(row["nuevo_energia_z3_mwh"])

    rows: List[Dict[str, Any]] = []

    for zone in ["Z2", "Z3"]:
        legacy_dvc = totals[zone]["legacy_dvc"]
        new_dvc = totals[zone]["new_dvc"]
        delta = new_dvc - legacy_dvc
        legacy_energy = totals[zone]["legacy_energy"]
        new_energy = totals[zone]["new_energy"]

        rows.append(
            {
                "zona": zone,
                "legacy_dvc_usd": f"{legacy_dvc:.12f}",
                "nuevo_dvc_usd": f"{new_dvc:.12f}",
                "delta_dvc_usd": f"{delta:.12f}",
                "abs_delta_dvc_usd": f"{abs(delta):.12f}",
                "pct_delta_dvc": fmt_float(pct_delta(new_dvc, legacy_dvc), 12),
                "legacy_energia_mwh": f"{legacy_energy:.12f}",
                "nuevo_energia_mwh": f"{new_energy:.12f}",
                "delta_energia_mwh": f"{(new_energy - legacy_energy):.12f}",
            }
        )

    return rows


def build_day_rows(comparison_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    acc: Dict[str, Dict[str, float]] = defaultdict(
        lambda: {"legacy_z2": 0.0, "legacy_z3": 0.0, "new_z2": 0.0, "new_z3": 0.0}
    )
    hours_by_day: Dict[str, Set[int]] = defaultdict(set)

    for row in comparison_rows:
        date_key = str(row["fecha_operacional"])
        hours_by_day[date_key].add(int(row["hora_operacional"]))

        acc[date_key]["legacy_z2"] += parse_float(row["legacy_dvc_z2_usd"])
        acc[date_key]["legacy_z3"] += parse_float(row["legacy_dvc_z3_usd"])
        acc[date_key]["new_z2"] += parse_float(row["nuevo_dvc_z2_usd"])
        acc[date_key]["new_z3"] += parse_float(row["nuevo_dvc_z3_usd"])

    rows: List[Dict[str, Any]] = []

    for date_key in sorted(acc):
        legacy_z2 = acc[date_key]["legacy_z2"]
        legacy_z3 = acc[date_key]["legacy_z3"]
        new_z2 = acc[date_key]["new_z2"]
        new_z3 = acc[date_key]["new_z3"]

        legacy_total = legacy_z2 + legacy_z3
        new_total = new_z2 + new_z3
        delta_z2 = new_z2 - legacy_z2
        delta_z3 = new_z3 - legacy_z3
        delta_total = new_total - legacy_total

        hour_count = len(hours_by_day[date_key])
        if hour_count == 23:
            day_profile = "23h_day"
        elif hour_count == 24:
            day_profile = "24h_day"
        elif hour_count == 25:
            day_profile = "25h_day"
        else:
            day_profile = "non_standard_day"

        rows.append(
            {
                "fecha": date_key,
                "operational_hour_count": hour_count,
                "day_profile": day_profile,
                "legacy_dvc_z2_usd": f"{legacy_z2:.12f}",
                "legacy_dvc_z3_usd": f"{legacy_z3:.12f}",
                "legacy_dvc_total_usd": f"{legacy_total:.12f}",
                "nuevo_dvc_z2_usd": f"{new_z2:.12f}",
                "nuevo_dvc_z3_usd": f"{new_z3:.12f}",
                "nuevo_dvc_total_usd": f"{new_total:.12f}",
                "delta_dvc_z2_usd": f"{delta_z2:.12f}",
                "delta_dvc_z3_usd": f"{delta_z3:.12f}",
                "delta_dvc_total_usd": f"{delta_total:.12f}",
                "abs_delta_dvc_total_usd": f"{abs(delta_total):.12f}",
            }
        )

    return rows


def build_ma_comparison_rows(comparison_rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []

    for row in comparison_rows:
        for zone in ["Z2", "Z3"]:
            if zone == "Z2":
                legacy = row["mai_legacy_z2_usd_mwh"]
                new = row["mai_eq_nuevo_z2_usd_mwh"]
            else:
                legacy = row["mai_legacy_z3_usd_mwh"]
                new = row["mai_eq_nuevo_z3_usd_mwh"]

            if legacy == "" or new == "":
                delta = ""
                abs_delta = ""
            else:
                delta_value = parse_float(new) - parse_float(legacy)
                delta = f"{delta_value:.12f}"
                abs_delta = f"{abs(delta_value):.12f}"

            rows.append(
                {
                    "fecha": row["fecha"],
                    "fecha_operacional": row["fecha_operacional"],
                    "hora_operacional": row["hora_operacional"],
                    "hora_mes_operacional": row["hora_mes_operacional"],
                    "hora": row["hora"],
                    "fecha_hora": row["fecha_hora"],
                    "zona": zone,
                    "mai_legacy_usd_mwh": legacy,
                    "mai_eq_nuevo_usd_mwh": new,
                    "delta_mai_usd_mwh": delta,
                    "abs_delta_mai_usd_mwh": abs_delta,
                }
            )

    return rows


def build_band_diagnostic_rows(
    *,
    comparison_rows: List[Dict[str, Any]],
    mai_15min_z2: Dict[HourKey, Dict[int, Dict[str, Any]]],
    mai_15min_z3: Dict[HourKey, Dict[int, Dict[str, Any]]],
    legacy_mai_z2: Dict[HourKey, Dict[str, Any]],
    legacy_mai_z3: Dict[HourKey, Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    change_count = 0
    incomplete_quarters = 0

    for comp in comparison_rows:
        key = (str(comp["fecha_operacional"]), int(comp["hora_operacional"]))

        for zone in ["Z2", "Z3"]:
            if zone == "Z2":
                mai_15 = mai_15min_z2
                legacy_mai = legacy_mai_z2
                mai_eq_new = comp["mai_eq_nuevo_z2_usd_mwh"]
                dvc_legacy = comp["legacy_dvc_z2_usd"]
                dvc_new = comp["nuevo_dvc_z2_usd"]
                delta_dvc = comp["delta_dvc_z2_usd"]
            else:
                mai_15 = mai_15min_z3
                legacy_mai = legacy_mai_z3
                mai_eq_new = comp["mai_eq_nuevo_z3_usd_mwh"]
                dvc_legacy = comp["legacy_dvc_z3_usd"]
                dvc_new = comp["nuevo_dvc_z3_usd"]
                delta_dvc = comp["delta_dvc_z3_usd"]

            q_rows = mai_15.get(key, {})
            legacy = legacy_mai.get(key, {})

            if len(q_rows) != 4:
                incomplete_quarters += 1

            cmg_values: Dict[int, Any] = {}
            band_values: Dict[int, Any] = {}
            mai_values: Dict[int, Any] = {}

            for qh in [1, 2, 3, 4]:
                item = q_rows.get(qh, {})
                cmg_values[qh] = item.get("cmg", "")
                band_values[qh] = item.get("banda", "")
                mai_values[qh] = item.get("mai", "")

            bands_present = [str(value) for value in band_values.values() if str(value).strip()]
            distinct_bands = sorted(set(bands_present))
            band_change = len(distinct_bands) > 1

            if band_change:
                change_count += 1

            cmg_q = [
                float(cmg_values[qh])
                for qh in [1, 2, 3, 4]
                if cmg_values[qh] not in ("", None)
            ]
            cmg_avg_from_q = sum(cmg_q) / len(cmg_q) if cmg_q else ""

            if legacy.get("cmg", "") not in ("", None):
                cmg_promedio_legacy = legacy["cmg"]
            else:
                cmg_promedio_legacy = cmg_avg_from_q

            rows.append(
                {
                    "fecha": comp["fecha"],
                    "fecha_operacional": comp["fecha_operacional"],
                    "hora_operacional": comp["hora_operacional"],
                    "hora_mes_operacional": comp["hora_mes_operacional"],
                    "hora": comp["hora"],
                    "zona": zone,
                    "cmg_q1": fmt_float(cmg_values[1], 12),
                    "cmg_q2": fmt_float(cmg_values[2], 12),
                    "cmg_q3": fmt_float(cmg_values[3], 12),
                    "cmg_q4": fmt_float(cmg_values[4], 12),
                    "banda_q1": band_values[1],
                    "banda_q2": band_values[2],
                    "banda_q3": band_values[3],
                    "banda_q4": band_values[4],
                    "mai_q1": fmt_float(mai_values[1], 12),
                    "mai_q2": fmt_float(mai_values[2], 12),
                    "mai_q3": fmt_float(mai_values[3], 12),
                    "mai_q4": fmt_float(mai_values[4], 12),
                    "cmg_promedio_legacy": fmt_float(cmg_promedio_legacy, 12),
                    "mai_legacy": fmt_float(legacy.get("mai", ""), 12),
                    "mai_eq_nuevo": mai_eq_new,
                    "dvc_legacy": dvc_legacy,
                    "dvc_nuevo": dvc_new,
                    "delta_dvc": delta_dvc,
                    "bandas_distintas": "|".join(distinct_bands),
                    "cambio_banda_intrahora": "SI" if band_change else "NO",
                    "cuartos_observados": len(q_rows),
                }
            )

    metrics = {
        "zona_horas_con_cambio_banda_intrahora": change_count,
        "zona_horas_con_cuartos_incompletos": incomplete_quarters,
    }

    return rows, metrics


def build_summary(
    *,
    yyyymm: str,
    baseline_root: Path,
    actual_root: Path,
    comparison_rows: List[Dict[str, Any]],
    zone_rows: List[Dict[str, Any]],
    day_rows: List[Dict[str, Any]],
    band_metrics: Dict[str, Any],
    input_paths: Dict[str, Optional[Path]],
    calendar_metrics: Dict[str, Any],
) -> Dict[str, Any]:
    legacy_total = sum(parse_float(row["legacy_dvc_total_usd"]) for row in comparison_rows)
    new_total = sum(parse_float(row["nuevo_dvc_total_usd"]) for row in comparison_rows)
    delta_total = new_total - legacy_total
    abs_hourly_deltas = [parse_float(row["abs_delta_dvc_total_usd"]) for row in comparison_rows]

    nonzero_hours = sum(
        1
        for row in comparison_rows
        if parse_float(row["abs_delta_dvc_total_usd"]) > EPS
    )
    zero_energy_z2 = sum(1 for row in comparison_rows if row["zero_energy_z2"] == "SI")
    zero_energy_z3 = sum(1 for row in comparison_rows if row["zero_energy_z3"] == "SI")
    zero_energy_any = sum(
        1
        for row in comparison_rows
        if row["zero_energy_z2"] == "SI" or row["zero_energy_z3"] == "SI"
    )

    legacy_missing_hours = sum(1 for row in comparison_rows if row["legacy_missing"] == "SI")
    nuevo_missing_hours = sum(1 for row in comparison_rows if row["nuevo_missing"] == "SI")

    return {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "baseline_root": str(baseline_root),
        "actual_root": str(actual_root),
        "methodology": {
            "baseline": BASELINE_METHOD,
            "actual": NEW_METHOD,
            "comparison_role": "validacion_formal_antes_despues",
            "calendar_model": "operational_calendar",
            "hourly_join_key": ["fecha_operacional", "hora_operacional"],
            "does_not_assume_24h_days": True,
            "does_not_assume_720h_months": True,
        },
        "inputs": {
            key: str(path) if path is not None else None
            for key, path in input_paths.items()
        },
        "metrics": {
            "DVC_legacy_total_usd": legacy_total,
            "DVC_nuevo_total_usd": new_total,
            "diferencia_absoluta_usd": delta_total,
            "diferencia_porcentual": pct_delta(new_total, legacy_total),
            "maxima_diferencia_horaria_absoluta_usd": max(abs_hourly_deltas) if abs_hourly_deltas else 0.0,
            "percentil_95_diferencia_horaria_absoluta_usd": percentile(abs_hourly_deltas, 0.95),
            "numero_horas_con_diferencia_distinta_de_cero": nonzero_hours,
            "numero_horas_total": len(comparison_rows),
            "numero_horas_legacy_faltantes": legacy_missing_hours,
            "numero_horas_nuevo_faltantes": nuevo_missing_hours,
            "numero_horas_con_cambio_banda_intrahora": band_metrics["zona_horas_con_cambio_banda_intrahora"],
            "numero_horas_con_energia_equivalente_cero_z2": zero_energy_z2,
            "numero_horas_con_energia_equivalente_cero_z3": zero_energy_z3,
            "numero_horas_con_energia_equivalente_cero_en_alguna_zona": zero_energy_any,
            "zona_horas_con_cuartos_incompletos": band_metrics["zona_horas_con_cuartos_incompletos"],
        },
        "operational_calendar": calendar_metrics,
        "by_zone": zone_rows,
        "by_day": day_rows,
    }


def build_validation_rows(
    *,
    paths: Dict[str, Optional[Path]],
    comparison_rows: List[Dict[str, Any]],
    band_metrics: Dict[str, Any],
    calendar_metrics_rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    validations: List[Dict[str, Any]] = []

    for key, path in paths.items():
        validations.append(
            {
                "categoria": "inputs",
                "validacion": key,
                "resultado": "OK" if path is not None and path.exists() else "NO_ENCONTRADO",
                "detalle": str(path) if path is not None else "",
            }
        )

    validations.append(
        {
            "categoria": "comparacion",
            "validacion": "filas_horarias_operacionales",
            "resultado": "OK" if comparison_rows else "ERROR",
            "detalle": f"filas={len(comparison_rows)}",
        }
    )

    legacy_missing = sum(1 for row in comparison_rows if row["legacy_missing"] == "SI")
    nuevo_missing = sum(1 for row in comparison_rows if row["nuevo_missing"] == "SI")

    validations.append(
        {
            "categoria": "comparacion",
            "validacion": "horas_faltantes_legacy",
            "resultado": "INFO" if legacy_missing else "OK",
            "detalle": str(legacy_missing),
        }
    )
    validations.append(
        {
            "categoria": "comparacion",
            "validacion": "horas_faltantes_nuevo",
            "resultado": "OK" if nuevo_missing == 0 else "WARNING",
            "detalle": str(nuevo_missing),
        }
    )
    validations.append(
        {
            "categoria": "bandas",
            "validacion": "cambios_banda_intrahora",
            "resultado": "INFO",
            "detalle": str(band_metrics["zona_horas_con_cambio_banda_intrahora"]),
        }
    )
    validations.append(
        {
            "categoria": "bandas",
            "validacion": "cuartos_incompletos",
            "resultado": "OK" if band_metrics["zona_horas_con_cuartos_incompletos"] == 0 else "WARNING",
            "detalle": str(band_metrics["zona_horas_con_cuartos_incompletos"]),
        }
    )

    for row in calendar_metrics_rows:
        validations.append(
            {
                "categoria": "calendario_operacional",
                "validacion": str(row["scope_name"]),
                "resultado": str(row["validation_status"]),
                "detalle": (
                    f"horas={row['unique_operational_hours']}; "
                    f"intervalos={row['unique_operational_15min_intervals']}; "
                    f"distribucion={row['day_hour_distribution']}"
                ),
            }
        )

    return validations


def style_header(cell) -> None:
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill("solid", fgColor="1F4E78")
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    cell.border = Border(bottom=Side(style="thin", color="D9E2F3"))


def autofit(ws, max_width: int = 42) -> None:
    for col_idx in range(1, ws.max_column + 1):
        max_len = 0

        for row_idx in range(1, min(ws.max_row, 5000) + 1):
            value = ws.cell(row=row_idx, column=col_idx).value
            if value is None:
                continue
            max_len = max(max_len, len(str(value)))

        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 2, 10), max_width)


def safe_sheet_name(name: str) -> str:
    clean = re.sub(r"[:\\/?*\[\]]+", "_", name.strip())
    return clean[:31]


def write_table(ws, headers: List[str], rows: Iterable[Dict[str, Any]]) -> None:
    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        style_header(cell)

    for row_idx, row in enumerate(rows, start=2):
        for col_idx, header in enumerate(headers, start=1):
            ws.cell(row=row_idx, column=col_idx, value=row.get(header, ""))

    ws.freeze_panes = "A2"
    autofit(ws)


def flatten_summary(summary: Dict[str, Any]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []

    for key, value in summary["metrics"].items():
        rows.append({"campo": key, "valor": value})

    calendar = summary.get("operational_calendar", {})
    if isinstance(calendar, Mapping):
        for key, value in calendar.items():
            if key == "metrics":
                continue
            rows.append({"campo": f"calendar_{key}", "valor": json.dumps(value, ensure_ascii=False)})

    return rows


def write_excel(
    path: Path,
    *,
    summary: Dict[str, Any],
    comparison_rows: List[Dict[str, Any]],
    zone_rows: List[Dict[str, Any]],
    day_rows: List[Dict[str, Any]],
    ma_rows: List[Dict[str, Any]],
    diagnostic_rows: List[Dict[str, Any]],
    calendar_rows: List[Dict[str, Any]],
    validation_rows: List[Dict[str, Any]],
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()

    ws_summary = wb.active
    ws_summary.title = safe_sheet_name("Resumen")
    write_table(ws_summary, ["campo", "valor"], flatten_summary(summary))

    write_table(wb.create_sheet("Comparacion_Horaria"), COMPARISON_FIELDS, comparison_rows)
    write_table(wb.create_sheet("Diferencias_Zona"), ZONE_FIELDS, zone_rows)
    write_table(wb.create_sheet("Diferencias_Dia"), DAY_FIELDS, day_rows)
    write_table(wb.create_sheet("MA_Comparacion"), MA_COMPARISON_FIELDS, ma_rows)
    write_table(wb.create_sheet("Diagnostico_Bandas"), BAND_DIAGNOSTIC_FIELDS, diagnostic_rows)
    write_table(wb.create_sheet("Calendario"), CALENDAR_DIAGNOSTIC_FIELDS, calendar_rows)
    write_table(wb.create_sheet("Validaciones"), VALIDATION_FIELDS, validation_rows)

    wb.save(path)


def discover_inputs(
    *,
    yyyymm: str,
    baseline_root: Path,
    actual_root: Path,
) -> Dict[str, Optional[Path]]:
    baseline_hourly_candidates = [
        f"reports/dvc/{yyyymm}/dvc_horario__{yyyymm}.csv",
        f"dvc_horario__{yyyymm}.csv",
        f"reports\\dvc\\{yyyymm}\\dvc_horario__{yyyymm}.csv",
    ]
    actual_hourly_candidates = [
        f"reports/dvc/{yyyymm}/dvc_horario__{yyyymm}.csv",
        f"dvc_horario__{yyyymm}.csv",
    ]
    actual_dvc_15min_candidates = [
        f"reports/dvc/{yyyymm}/dvc_15min__{yyyymm}.csv",
        f"dvc_15min__{yyyymm}.csv",
    ]

    baseline_mai_z2_candidates = [
        f"data/processed/{yyyymm}/ma/mai/mai_1h__z2__{yyyymm}.csv",
        f"data/processed/{yyyymm}/ma/mai_1h/mai_1h__z2__{yyyymm}.csv",
        f"mai_1h__z2__{yyyymm}.csv",
    ]
    baseline_mai_z3_candidates = [
        f"data/processed/{yyyymm}/ma/mai/mai_1h__z3__{yyyymm}.csv",
        f"data/processed/{yyyymm}/ma/mai_1h/mai_1h__z3__{yyyymm}.csv",
        f"mai_1h__z3__{yyyymm}.csv",
    ]
    actual_mai_z2_candidates = [
        f"data/processed/{yyyymm}/ma/mai_15min/mai_15min__z2__{yyyymm}.csv",
    ]
    actual_mai_z3_candidates = [
        f"data/processed/{yyyymm}/ma/mai_15min/mai_15min__z3__{yyyymm}.csv",
    ]

    paths = {
        "baseline_dvc_horario": find_existing(baseline_root, baseline_hourly_candidates),
        "actual_dvc_horario": find_existing(actual_root, actual_hourly_candidates),
        "actual_dvc_15min": find_existing(actual_root, actual_dvc_15min_candidates),
        "baseline_mai_1h_z2": find_existing(baseline_root, baseline_mai_z2_candidates),
        "baseline_mai_1h_z3": find_existing(baseline_root, baseline_mai_z3_candidates),
        "actual_mai_15min_z2": find_existing(actual_root, actual_mai_z2_candidates),
        "actual_mai_15min_z3": find_existing(actual_root, actual_mai_z3_candidates),
    }

    paths["baseline_dvc_horario"] = require_file(
        paths["baseline_dvc_horario"],
        "DVC horario baseline legacy",
        baseline_hourly_candidates,
    )
    paths["actual_dvc_horario"] = require_file(
        paths["actual_dvc_horario"],
        "DVC horario nuevo",
        actual_hourly_candidates,
    )
    paths["actual_mai_15min_z2"] = require_file(
        paths["actual_mai_15min_z2"],
        "MAi 15min actual Z2",
        actual_mai_z2_candidates,
    )
    paths["actual_mai_15min_z3"] = require_file(
        paths["actual_mai_15min_z3"],
        "MAi 15min actual Z3",
        actual_mai_z3_candidates,
    )

    return paths


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Compara metodología legacy horaria v0.1.0 contra metodología "
            "quinceminutal v0.3.0 para MA/DVC usando calendario operacional."
        )
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--periodo", type=str, help="Periodo YYYY-MM o YYYYMM.")
    group.add_argument("--yymm", type=str, help="Periodo YYMM.")

    parser.add_argument(
        "--baseline",
        type=str,
        required=True,
        help="Carpeta baseline v0.1.0. Ej: _comparaciones\\baseline_v0.1.0",
    )
    parser.add_argument(
        "--actual",
        type=str,
        default=".",
        help="Raíz de la corrida actual v0.3.0. Default: .",
    )
    parser.add_argument(
        "--delimiter",
        type=str,
        default=";",
        help="Delimitador CSV. Default: ;",
    )
    parser.add_argument(
        "--encoding",
        type=str,
        default="utf-8",
        help="Encoding CSV. Default: utf-8",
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

    repo_root = find_project_root(Path(__file__).resolve().parent)

    baseline_root = Path(args.baseline)
    if not baseline_root.is_absolute():
        baseline_root = (repo_root / baseline_root).resolve()
    else:
        baseline_root = baseline_root.resolve()

    actual_root = Path(args.actual)
    if not actual_root.is_absolute():
        actual_root = (repo_root / actual_root).resolve()
    else:
        actual_root = actual_root.resolve()

    if not baseline_root.exists():
        raise FileNotFoundError(f"No existe carpeta baseline: {baseline_root}")

    if not actual_root.exists():
        raise FileNotFoundError(f"No existe carpeta actual: {actual_root}")

    calendar_config_path, calendar_config = load_calendar_config(actual_root)
    expected_profile = expected_profile_for_period(calendar_config, yyyymm) if calendar_config else None

    LOGGER.info("Periodo: %s", yyyymm)
    LOGGER.info("Baseline root: %s", baseline_root)
    LOGGER.info("Actual root: %s", actual_root)
    LOGGER.info("Calendario operacional: %s", calendar_config_path)

    paths = discover_inputs(
        yyyymm=yyyymm,
        baseline_root=baseline_root,
        actual_root=actual_root,
    )

    for key, path in paths.items():
        LOGGER.info("%s: %s", key, path)

    legacy_hourly = load_hourly_dvc(
        paths["baseline_dvc_horario"],
        year=year,
        month=month,
        delimiter=args.delimiter,
        encoding=args.encoding,
    )
    new_hourly = load_hourly_dvc(
        paths["actual_dvc_horario"],
        year=year,
        month=month,
        delimiter=args.delimiter,
        encoding=args.encoding,
    )

    legacy_mai_z2 = load_mai_legacy_1h(
        paths.get("baseline_mai_1h_z2"),
        zona="Z2",
        year=year,
        month=month,
        delimiter=args.delimiter,
        encoding=args.encoding,
    )
    legacy_mai_z3 = load_mai_legacy_1h(
        paths.get("baseline_mai_1h_z3"),
        zona="Z3",
        year=year,
        month=month,
        delimiter=args.delimiter,
        encoding=args.encoding,
    )

    mai_15min_z2 = load_mai_15min(
        paths["actual_mai_15min_z2"],
        zona="Z2",
        year=year,
        month=month,
        delimiter=args.delimiter,
        encoding=args.encoding,
    )
    mai_15min_z3 = load_mai_15min(
        paths["actual_mai_15min_z3"],
        zona="Z3",
        year=year,
        month=month,
        delimiter=args.delimiter,
        encoding=args.encoding,
    )

    comparison_rows = build_comparison_rows(
        legacy_hourly=legacy_hourly,
        new_hourly=new_hourly,
    )

    zone_rows = build_zone_rows(comparison_rows)
    day_rows = build_day_rows(comparison_rows)
    ma_rows = build_ma_comparison_rows(comparison_rows)

    diagnostic_rows, band_metrics = build_band_diagnostic_rows(
        comparison_rows=comparison_rows,
        mai_15min_z2=mai_15min_z2,
        mai_15min_z3=mai_15min_z3,
        legacy_mai_z2=legacy_mai_z2,
        legacy_mai_z3=legacy_mai_z3,
    )

    actual_15min_keys_z2 = {
        (date_key, hour_key, qh)
        for (date_key, hour_key), qdict in mai_15min_z2.items()
        for qh in qdict
    }
    actual_15min_keys_z3 = {
        (date_key, hour_key, qh)
        for (date_key, hour_key), qdict in mai_15min_z3.items()
        for qh in qdict
    }

    calendar_metrics = {
        "calendar_config": str(calendar_config_path) if calendar_config_path else None,
        "expected_month_profile": expected_profile,
        "baseline_dvc_horario": calendar_metrics_from_hour_keys(
            legacy_hourly.keys(),
            scope_name="baseline_dvc_horario",
            expected_profile=expected_profile,
        ),
        "actual_dvc_horario": calendar_metrics_from_hour_keys(
            new_hourly.keys(),
            scope_name="actual_dvc_horario",
            expected_profile=expected_profile,
        ),
        "comparison_union": calendar_metrics_from_hour_keys(
            {(row["fecha_operacional"], int(row["hora_operacional"])) for row in comparison_rows},
            scope_name="comparison_union",
            expected_profile=expected_profile,
        ),
        "actual_mai_15min_z2": calendar_metrics_from_15min_keys(
            actual_15min_keys_z2,
            scope_name="actual_mai_15min_z2",
            expected_profile=expected_profile,
        ),
        "actual_mai_15min_z3": calendar_metrics_from_15min_keys(
            actual_15min_keys_z3,
            scope_name="actual_mai_15min_z3",
            expected_profile=expected_profile,
        ),
    }

    calendar_rows = [
        calendar_validation_row(calendar_metrics["baseline_dvc_horario"]),
        calendar_validation_row(calendar_metrics["actual_dvc_horario"]),
        calendar_validation_row(calendar_metrics["comparison_union"]),
        calendar_validation_row(calendar_metrics["actual_mai_15min_z2"]),
        calendar_validation_row(calendar_metrics["actual_mai_15min_z3"]),
    ]

    summary = build_summary(
        yyyymm=yyyymm,
        baseline_root=baseline_root,
        actual_root=actual_root,
        comparison_rows=comparison_rows,
        zone_rows=zone_rows,
        day_rows=day_rows,
        band_metrics=band_metrics,
        input_paths=paths,
        calendar_metrics=calendar_metrics,
    )

    validation_rows = build_validation_rows(
        paths=paths,
        comparison_rows=comparison_rows,
        band_metrics=band_metrics,
        calendar_metrics_rows=calendar_rows,
    )

    out_dir = (actual_root / "reports" / "validation" / yyyymm).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    out_xlsx = out_dir / f"comparacion_metodologias__{yyyymm}.xlsx"
    out_csv = out_dir / f"comparacion_metodologias__{yyyymm}.csv"
    out_summary = out_dir / f"comparacion_metodologias__{yyyymm}__resumen.json"
    out_diagnostic = out_dir / f"diagnostico_bandas_intrahora__{yyyymm}.csv"
    out_calendar = out_dir / f"diagnostico_calendario_operacional__{yyyymm}.csv"

    write_csv(out_csv, COMPARISON_FIELDS, comparison_rows, delimiter=args.delimiter)
    write_csv(out_diagnostic, BAND_DIAGNOSTIC_FIELDS, diagnostic_rows, delimiter=args.delimiter)
    write_csv(out_calendar, CALENDAR_DIAGNOSTIC_FIELDS, calendar_rows, delimiter=args.delimiter)

    out_summary.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    write_excel(
        out_xlsx,
        summary=summary,
        comparison_rows=comparison_rows,
        zone_rows=zone_rows,
        day_rows=day_rows,
        ma_rows=ma_rows,
        diagnostic_rows=diagnostic_rows,
        calendar_rows=calendar_rows,
        validation_rows=validation_rows,
    )

    LOGGER.info("Comparación metodológica OK")
    LOGGER.info("Excel: %s", out_xlsx)
    LOGGER.info("CSV comparación: %s", out_csv)
    LOGGER.info("Resumen JSON: %s", out_summary)
    LOGGER.info("Diagnóstico bandas: %s", out_diagnostic)
    LOGGER.info("Diagnóstico calendario: %s", out_calendar)
    LOGGER.info("Horas comparación: %s", len(comparison_rows))
    LOGGER.info("DVC legacy total [US$]: %.6f", summary["metrics"]["DVC_legacy_total_usd"])
    LOGGER.info("DVC nuevo total [US$]: %.6f", summary["metrics"]["DVC_nuevo_total_usd"])
    LOGGER.info("Diferencia absoluta [US$]: %.6f", summary["metrics"]["diferencia_absoluta_usd"])


if __name__ == "__main__":
    main()
