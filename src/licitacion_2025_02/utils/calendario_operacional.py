#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Utilidades de calendario operacional para MA/DVC 15min.

Este módulo centraliza la construcción de claves operacionales de intervalo.
La regla principal es que los cruces y consolidaciones de la metodología
quinceminutal deben realizarse con:

    fecha_operacional + hora_operacional + cuarto_hora

y no con un timestamp calendario estándar.

Esto evita colapsar intervalos reales en meses con cambio de hora, por ejemplo:

    2026-04-04 hora 25 cuarto 1 != 2026-04-05 hora 1 cuarto 1

El timestamp queda permitido solo como referencia auxiliar.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


DATE_COMPACT_RE = re.compile(r"^\d{8}$")
PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")

VALID_QUARTER_HOURS = {1, 2, 3, 4}
STANDARD_OPERATIONAL_HOURS = set(range(1, 25))
MAX_SUPPORTED_OPERATIONAL_HOUR = 25


DEFAULT_FIELD_ALIASES: Dict[str, Tuple[str, ...]] = {
    "fecha_operacional": (
        "fecha_operacional",
        "fecha",
        "fecha_medicion",
        "fecha_medición",
        "date",
        "dia",
        "día",
    ),
    "hora_operacional": (
        "hora_operacional",
        "hora_dia_operacional",
        "hora_día_operacional",
        "hora_local",
    ),
    "hora": (
        "hora",
        "hora_oper",
        "hora_registro",
    ),
    "hora_mes_operacional": (
        "hora_mes_operacional",
        "hora_mes",
        "hora_correlativa_mes",
        "hora_correlativo",
        "hora_correlativa",
    ),
    "cuarto_hora": (
        "cuarto_hora",
        "cuarto de hora",
        "cuarto_de_hora",
        "qh",
        "qhora",
        "quarter_hour",
        "intervalo",
    ),
    "timestamp": (
        "timestamp_intervalo",
        "timestamp_referencia",
        "timestamp",
        "fecha_hora",
        "datetime",
        "date_time",
    ),
}


@dataclass(frozen=True)
class OperationalInterval:
    """Intervalo quinceminutal bajo calendario operacional."""

    fecha_operacional: str
    fecha_operacional_compacta: str
    hora_operacional: int
    cuarto_hora: int
    intervalo_operacional: str
    timestamp_referencia: str
    timestamp_referencia_ambigua: bool
    source: str = "operational_fields"
    hora_mes_operacional: Optional[int] = None

    def with_hora_mes_operacional(self, value: int) -> "OperationalInterval":
        return replace(self, hora_mes_operacional=value)

    @property
    def hour_key(self) -> Tuple[str, int]:
        return (self.fecha_operacional, self.hora_operacional)

    @property
    def interval_key(self) -> Tuple[str, int, int]:
        return (self.fecha_operacional, self.hora_operacional, self.cuarto_hora)

    def to_output_fields(self) -> Dict[str, Any]:
        return {
            "fecha_operacional": self.fecha_operacional,
            "hora_operacional": self.hora_operacional,
            "cuarto_hora": self.cuarto_hora,
            "intervalo_operacional": self.intervalo_operacional,
            "hora_mes_operacional": self.hora_mes_operacional,
            "timestamp_referencia": self.timestamp_referencia,
            "timestamp_referencia_ambigua": self.timestamp_referencia_ambigua,
        }

    def to_manifest_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class OperationalDayProfile:
    """Resumen de horas e intervalos observados para una fecha operacional."""

    fecha_operacional: str
    operational_hours: List[int]
    operational_hour_count: int
    interval_count: int
    missing_quarter_count: int
    profile: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def normalize_header(value: Any) -> str:
    """Normaliza encabezados de CSV/Excel para búsqueda robusta."""
    text = str(value).replace("\ufeff", "").strip()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text


def normalize_text(value: Any) -> str:
    """Normaliza texto para comparación no sensible a acentos ni mayúsculas."""
    text = str(value).strip()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.upper()
    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalized_row(row: Mapping[str, Any]) -> Dict[str, Any]:
    """Devuelve una fila con llaves normalizadas, preservando valores."""
    return {normalize_header(key): value for key, value in row.items()}


def get_first(
    row: Mapping[str, Any],
    candidates: Sequence[str],
    default: Any = "",
) -> Any:
    """Obtiene el primer valor no vacío entre candidatos de encabezado."""
    norm = normalized_row(row)

    for candidate in candidates:
        key = normalize_header(candidate)
        if key in norm:
            value = norm[key]
            if value is not None and str(value).strip() != "":
                return value

    return default


def get_first_by_alias(
    row: Mapping[str, Any],
    alias_name: str,
    *,
    aliases: Optional[Mapping[str, Sequence[str]]] = None,
    default: Any = "",
) -> Any:
    alias_map = aliases or DEFAULT_FIELD_ALIASES
    candidates = alias_map.get(alias_name, ())
    return get_first(row, candidates, default=default)


def parse_int(value: Any, *, field_name: str) -> int:
    """Parsea un entero aceptando valores tipo 1, 1.0 o numéricos."""
    if isinstance(value, bool):
        raise ValueError(f"{field_name} inválido: {value!r}")

    if isinstance(value, int):
        return value

    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        raise ValueError(f"{field_name} debe ser entero: {value!r}")

    text = str(value).strip().replace(",", ".")
    if text == "":
        raise ValueError(f"{field_name} vacío.")

    try:
        number = float(text)
    except ValueError as exc:
        raise ValueError(f"{field_name} no numérico: {value!r}") from exc

    if not number.is_integer():
        raise ValueError(f"{field_name} debe ser entero: {value!r}")

    return int(number)


def parse_operational_hour(value: Any, *, allow_hour_25: bool = True) -> int:
    hour = parse_int(value, field_name="hora_operacional")
    max_hour = MAX_SUPPORTED_OPERATIONAL_HOUR if allow_hour_25 else 24

    if not (1 <= hour <= max_hour):
        raise ValueError(
            f"hora_operacional fuera de rango: {hour}. "
            f"Rango permitido: 1..{max_hour}."
        )

    return hour


def parse_quarter_hour(value: Any) -> int:
    quarter = parse_int(value, field_name="cuarto_hora")

    if quarter not in VALID_QUARTER_HOURS:
        raise ValueError(
            f"cuarto_hora inválido: {quarter}. "
            f"Valores permitidos: {sorted(VALID_QUARTER_HOURS)}."
        )

    return quarter


def parse_period(period: str) -> Tuple[int, int, str]:
    text = str(period).strip()
    match = PERIOD_RE.match(text)

    if not match:
        raise ValueError(f"Periodo inválido: {period!r}. Use YYYY-MM o YYYYMM.")

    year = int(match.group("y"))
    month = int(match.group("m"))

    if not (1 <= month <= 12):
        raise ValueError(f"Mes inválido en periodo: {period!r}.")

    return year, month, f"{year}{month:02d}"


def parse_operational_date(value: Any) -> date:
    """Parsea fechas operacionales comunes: YYYYMMDD, YYYY-MM-DD, DD-MM-YYYY, etc."""
    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    text = str(value).strip()

    if not text:
        raise ValueError("fecha_operacional vacía.")

    if "T" in text or ":" in text:
        try:
            return datetime.fromisoformat(text.replace("Z", "")).date()
        except ValueError:
            pass

    if DATE_COMPACT_RE.match(text):
        return datetime.strptime(text, "%Y%m%d").date()

    formats = [
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%Y/%m/%d",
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
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue

    raise ValueError(f"No se pudo parsear fecha_operacional: {value!r}")


def parse_timestamp_reference(value: Any) -> datetime:
    text = str(value).strip()

    if not text:
        raise ValueError("timestamp vacío.")

    try:
        return datetime.fromisoformat(text.replace("Z", ""))
    except ValueError:
        pass

    formats = [
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M",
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

    raise ValueError(f"No se pudo parsear timestamp: {value!r}")


def compact_date(value: date) -> str:
    return value.strftime("%Y%m%d")


def format_operational_date(value: date) -> str:
    return value.strftime("%Y-%m-%d")


def build_intervalo_operacional(
    fecha_operacional: Any,
    hora_operacional: Any,
    cuarto_hora: Any,
) -> str:
    dt = parse_operational_date(fecha_operacional)
    hour = parse_operational_hour(hora_operacional)
    quarter = parse_quarter_hour(cuarto_hora)
    return f"{compact_date(dt)}_{hour:02d}_{quarter}"


def build_timestamp_reference(
    fecha_operacional: date,
    hora_operacional: int,
    cuarto_hora: int,
) -> Tuple[str, bool]:
    """
    Construye timestamp auxiliar cuando no es ambiguo.

    Para hora_operacional 25 se devuelve timestamp vacío y flag ambiguo, porque
    proyectarla al día siguiente colapsaría contra la hora 1 del día siguiente.
    """
    if hora_operacional not in STANDARD_OPERATIONAL_HOURS:
        return "", True

    timestamp = datetime(
        fecha_operacional.year,
        fecha_operacional.month,
        fecha_operacional.day,
        0,
        0,
    ) + timedelta(hours=hora_operacional - 1, minutes=(cuarto_hora - 1) * 15)

    return timestamp.isoformat(timespec="minutes"), False


def from_components(
    *,
    fecha_operacional: Any,
    hora_operacional: Any,
    cuarto_hora: Any,
    source: str = "operational_fields",
) -> OperationalInterval:
    op_date = parse_operational_date(fecha_operacional)
    hour = parse_operational_hour(hora_operacional)
    quarter = parse_quarter_hour(cuarto_hora)
    timestamp_ref, ambiguous = build_timestamp_reference(op_date, hour, quarter)

    return OperationalInterval(
        fecha_operacional=format_operational_date(op_date),
        fecha_operacional_compacta=compact_date(op_date),
        hora_operacional=hour,
        cuarto_hora=quarter,
        intervalo_operacional=f"{compact_date(op_date)}_{hour:02d}_{quarter}",
        timestamp_referencia=timestamp_ref,
        timestamp_referencia_ambigua=ambiguous,
        source=source,
    )


def from_timestamp(
    timestamp: Any,
    *,
    cuarto_hora: Any = "",
    source: str = "timestamp_fallback",
) -> OperationalInterval:
    """
    Construye intervalo desde timestamp solo como fallback.

    No permite representar hora 25. En flujos productivos se debe preferir
    fecha_operacional, hora_operacional y cuarto_hora explícitos.
    """
    dt = parse_timestamp_reference(timestamp).replace(second=0, microsecond=0)

    if dt.minute not in {0, 15, 30, 45}:
        raise ValueError(
            f"timestamp no cae en cuarto de hora exacto: {dt.isoformat(timespec='minutes')}"
        )

    if str(cuarto_hora).strip() != "":
        quarter = parse_quarter_hour(cuarto_hora)
    else:
        quarter = (dt.minute // 15) + 1

    return from_components(
        fecha_operacional=dt.date(),
        hora_operacional=dt.hour + 1,
        cuarto_hora=quarter,
        source=source,
    )


def from_row(
    row: Mapping[str, Any],
    *,
    aliases: Optional[Mapping[str, Sequence[str]]] = None,
    source: str = "row",
) -> OperationalInterval:
    """
    Construye un OperationalInterval desde una fila.

    Prioridad:
    1. fecha_operacional/fecha + hora_operacional/hora + cuarto_hora.
    2. timestamp + cuarto_hora o timestamp solo, como fallback.

    Si existe fecha y hora, la hora se interpreta como hora operacional de la
    fecha, no como timestamp calendario.
    """
    fecha_value = get_first_by_alias(row, "fecha_operacional", aliases=aliases)
    hora_operacional_value = get_first_by_alias(row, "hora_operacional", aliases=aliases)
    hora_value = get_first_by_alias(row, "hora", aliases=aliases)
    cuarto_value = get_first_by_alias(row, "cuarto_hora", aliases=aliases)
    timestamp_value = get_first_by_alias(row, "timestamp", aliases=aliases)

    hour_value = (
        hora_operacional_value
        if str(hora_operacional_value).strip() != ""
        else hora_value
    )

    if (
        str(fecha_value).strip() != ""
        and str(hour_value).strip() != ""
        and str(cuarto_value).strip() != ""
    ):
        return from_components(
            fecha_operacional=fecha_value,
            hora_operacional=hour_value,
            cuarto_hora=cuarto_value,
            source=source,
        )

    if str(timestamp_value).strip() != "":
        return from_timestamp(
            timestamp_value,
            cuarto_hora=cuarto_value,
            source=f"{source}:timestamp_fallback",
        )

    raise ValueError(
        "No fue posible construir intervalo_operacional. "
        "Se requieren fecha + hora + cuarto_hora, o timestamp como fallback."
    )


def operational_sort_key(interval: OperationalInterval) -> Tuple[str, int, int]:
    return (
        interval.fecha_operacional_compacta,
        interval.hora_operacional,
        interval.cuarto_hora,
    )


def build_hora_mes_operacional_map(
    intervals: Iterable[OperationalInterval],
) -> Dict[Tuple[str, int], int]:
    """Asigna correlativo mensual a cada hora operacional observada."""
    unique_hours = sorted(
        {interval.hour_key for interval in intervals},
        key=lambda key: (key[0].replace("-", ""), key[1]),
    )

    return {hour_key: idx for idx, hour_key in enumerate(unique_hours, start=1)}


def assign_hora_mes_operacional(
    intervals: Iterable[OperationalInterval],
) -> List[OperationalInterval]:
    interval_list = list(intervals)
    hour_map = build_hora_mes_operacional_map(interval_list)

    return [
        interval.with_hora_mes_operacional(hour_map[interval.hour_key])
        for interval in interval_list
    ]


def enrich_rows_with_operational_calendar(
    rows: Iterable[Mapping[str, Any]],
    *,
    aliases: Optional[Mapping[str, Sequence[str]]] = None,
    source: str = "row",
    overwrite_existing: bool = True,
) -> Tuple[List[Dict[str, Any]], List[OperationalInterval]]:
    """
    Agrega campos operacionales a una colección de filas.

    Devuelve:
    - filas enriquecidas;
    - lista de OperationalInterval con hora_mes_operacional asignada.
    """
    row_list = [dict(row) for row in rows]
    intervals = [
        from_row(row, aliases=aliases, source=f"{source}:{idx}")
        for idx, row in enumerate(row_list, start=1)
    ]
    intervals = assign_hora_mes_operacional(intervals)

    enriched: List[Dict[str, Any]] = []

    for row, interval in zip(row_list, intervals):
        out = dict(row)
        fields = interval.to_output_fields()

        for key, value in fields.items():
            if overwrite_existing or key not in out or str(out.get(key, "")).strip() == "":
                out[key] = value

        if (
            overwrite_existing
            or "timestamp_intervalo" not in out
            or str(out.get("timestamp_intervalo", "")).strip() == ""
        ):
            out["timestamp_intervalo"] = fields["timestamp_referencia"]

        if overwrite_existing or "fecha" not in out or str(out.get("fecha", "")).strip() == "":
            out["fecha"] = interval.fecha_operacional_compacta

        if overwrite_existing or "hora" not in out or str(out.get("hora", "")).strip() == "":
            out["hora"] = interval.hora_operacional

        enriched.append(out)

    return enriched, intervals


def build_day_profiles(intervals: Iterable[OperationalInterval]) -> List[OperationalDayProfile]:
    intervals_by_day_hour: Dict[Tuple[str, int], set[int]] = defaultdict(set)

    for interval in intervals:
        intervals_by_day_hour[interval.hour_key].add(interval.cuarto_hora)

    hours_by_day: Dict[str, List[int]] = defaultdict(list)
    missing_quarters_by_day: Dict[str, int] = defaultdict(int)
    interval_count_by_day: Dict[str, int] = defaultdict(int)

    for (op_date, hour), quarters in intervals_by_day_hour.items():
        hours_by_day[op_date].append(hour)
        interval_count_by_day[op_date] += len(quarters)
        missing_quarters_by_day[op_date] += len(VALID_QUARTER_HOURS - quarters)

    profiles: List[OperationalDayProfile] = []

    for op_date in sorted(hours_by_day):
        hours = sorted(hours_by_day[op_date])
        hour_count = len(hours)

        if hour_count == 23:
            profile = "23h_day"
        elif hour_count == 24:
            profile = "24h_day"
        elif hour_count == 25:
            profile = "25h_day"
        else:
            profile = "non_standard_day"

        profiles.append(
            OperationalDayProfile(
                fecha_operacional=op_date,
                operational_hours=hours,
                operational_hour_count=hour_count,
                interval_count=interval_count_by_day[op_date],
                missing_quarter_count=missing_quarters_by_day[op_date],
                profile=profile,
            )
        )

    return profiles


def interval_key_from_row(row: Mapping[str, Any]) -> str:
    value = get_first(row, ["intervalo_operacional"])

    if str(value).strip():
        return str(value).strip()

    return from_row(row).intervalo_operacional


def find_duplicate_operational_keys(
    rows: Iterable[Mapping[str, Any]],
    *,
    scope_fields: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """
    Detecta duplicados por intervalo_operacional, opcionalmente dentro de un alcance.

    Ejemplo de scope_fields:
        ["zona", "barra_pto_compra"]
    """
    scope_fields = list(scope_fields or [])
    counter: Counter[Tuple[Any, ...]] = Counter()

    for row in rows:
        key_parts: List[Any] = []

        for field in scope_fields:
            key_parts.append(get_first(row, [field], default=""))

        key_parts.append(interval_key_from_row(row))
        counter[tuple(key_parts)] += 1

    duplicates: List[Dict[str, Any]] = []

    for key, count in sorted(counter.items()):
        if count > 1:
            item = {field: key[idx] for idx, field in enumerate(scope_fields)}
            item["intervalo_operacional"] = key[-1]
            item["count"] = count
            duplicates.append(item)

    return duplicates


def build_calendar_metrics(
    intervals: Iterable[OperationalInterval],
    *,
    scope_name: str = "",
    expected_month_profile: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    interval_list = list(intervals)
    day_profiles = build_day_profiles(interval_list)

    unique_hours = {interval.hour_key for interval in interval_list}
    unique_intervals = {interval.interval_key for interval in interval_list}
    day_profile_counts = Counter(profile.profile for profile in day_profiles)
    day_hour_distribution = Counter(
        profile.operational_hour_count for profile in day_profiles
    )

    missing_quarter_count = sum(profile.missing_quarter_count for profile in day_profiles)
    timestamp_ambiguous_count = sum(
        1 for interval in interval_list if interval.timestamp_referencia_ambigua
    )

    metrics: Dict[str, Any] = {
        "scope_name": scope_name,
        "calendar_model": "operational_calendar",
        "primary_interval_key": "intervalo_operacional",
        "timestamp_policy": "auxiliary_only",
        "row_count": len(interval_list),
        "unique_operational_hours": len(unique_hours),
        "unique_operational_15min_intervals": len(unique_intervals),
        "day_count": len(day_profiles),
        "day_profile_counts": dict(sorted(day_profile_counts.items())),
        "day_hour_distribution": {
            str(key): value for key, value in sorted(day_hour_distribution.items())
        },
        "missing_quarter_count": missing_quarter_count,
        "timestamp_reference_ambiguous_count": timestamp_ambiguous_count,
        "has_23h_day": day_profile_counts.get("23h_day", 0) > 0,
        "has_25h_day": day_profile_counts.get("25h_day", 0) > 0,
        "day_profiles": [profile.to_dict() for profile in day_profiles],
    }

    if expected_month_profile:
        expected_hours = expected_month_profile.get("expected_operational_hours")
        expected_intervals = expected_month_profile.get("expected_15min_intervals_per_zone")

        metrics["expected_month_profile"] = dict(expected_month_profile)
        metrics["expected_operational_hours_match"] = (
            expected_hours is None or len(unique_hours) == int(expected_hours)
        )
        metrics["expected_15min_intervals_match"] = (
            expected_intervals is None or len(unique_intervals) == int(expected_intervals)
        )

    return metrics


def load_operational_calendar_config(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"No existe configuración de calendario operacional: {path}")

    text = path.read_text(encoding="utf-8").strip()

    if not text:
        raise ValueError(f"Configuración de calendario operacional vacía: {path}")

    data = json.loads(text)

    if not isinstance(data, dict):
        raise ValueError(f"La configuración debe tener objeto raíz JSON: {path}")

    return data


def expected_profile_for_period(
    config: Mapping[str, Any],
    period: str,
) -> Optional[Dict[str, Any]]:
    _year, _month, yyyymm = parse_period(period)
    profiles = config.get("expected_month_profiles", {})

    if not isinstance(profiles, Mapping):
        return None

    profile = profiles.get(yyyymm)

    if profile is None:
        return None

    return dict(profile)


def validate_metrics_against_expected_profile(metrics: Mapping[str, Any]) -> List[Dict[str, Any]]:
    issues: List[Dict[str, Any]] = []
    expected = metrics.get("expected_month_profile")

    if not expected:
        return issues

    expected_hours = expected.get("expected_operational_hours")
    expected_intervals = expected.get("expected_15min_intervals_per_zone")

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


def raise_on_critical_issues(issues: Iterable[Mapping[str, Any]]) -> None:
    critical = [
        issue
        for issue in issues
        if str(issue.get("severity", "")).upper() in {"ERROR", "CRITICAL"}
    ]

    if critical:
        details = "; ".join(str(issue.get("message", issue)) for issue in critical)
        raise ValueError(f"Validación de calendario operacional fallida: {details}")


def month_metrics_from_rows(
    rows: Iterable[Mapping[str, Any]],
    *,
    period: Optional[str] = None,
    config: Optional[Mapping[str, Any]] = None,
    scope_name: str = "",
    aliases: Optional[Mapping[str, Sequence[str]]] = None,
) -> Dict[str, Any]:
    intervals = assign_hora_mes_operacional(
        from_row(row, aliases=aliases, source=scope_name or "row")
        for row in rows
    )

    expected = None

    if period and config:
        expected = expected_profile_for_period(config, period)

    metrics = build_calendar_metrics(
        intervals,
        scope_name=scope_name,
        expected_month_profile=expected,
    )
    metrics["validation_issues"] = validate_metrics_against_expected_profile(metrics)

    return metrics


__all__ = [
    "DEFAULT_FIELD_ALIASES",
    "OperationalDayProfile",
    "OperationalInterval",
    "assign_hora_mes_operacional",
    "build_calendar_metrics",
    "build_hora_mes_operacional_map",
    "build_intervalo_operacional",
    "build_timestamp_reference",
    "compact_date",
    "enrich_rows_with_operational_calendar",
    "expected_profile_for_period",
    "find_duplicate_operational_keys",
    "format_operational_date",
    "from_components",
    "from_row",
    "from_timestamp",
    "get_first",
    "get_first_by_alias",
    "interval_key_from_row",
    "load_operational_calendar_config",
    "month_metrics_from_rows",
    "normalize_header",
    "normalize_text",
    "normalized_row",
    "operational_sort_key",
    "parse_operational_date",
    "parse_operational_hour",
    "parse_period",
    "parse_quarter_hour",
    "raise_on_critical_issues",
    "validate_metrics_against_expected_profile",
]