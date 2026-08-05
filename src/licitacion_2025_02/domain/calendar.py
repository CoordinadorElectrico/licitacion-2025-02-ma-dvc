"""Calendario operacional canónico para series de 15 minutos."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, timedelta
from typing import Any

from ..infrastructure.csv_io import get_first
from .errors import CalendarError, CalendarValidationError
from .period import parse_period

VALID_QUARTER_HOURS = frozenset({1, 2, 3, 4})
MAX_OPERATIONAL_HOUR = 25


@dataclass(frozen=True, slots=True)
class OperationalInterval:
    """Identidad temporal quinceminutal independiente del timestamp civil."""

    fecha_operacional: str
    hora_operacional: int
    cuarto_hora: int
    intervalo_operacional: str
    timestamp_referencia: str
    timestamp_referencia_ambigua: bool
    hora_mes_operacional: int | None = None
    source: str = "operational_fields"

    @property
    def hour_key(self) -> tuple[str, int]:
        return self.fecha_operacional, self.hora_operacional

    @property
    def interval_key(self) -> tuple[str, int, int]:
        return self.fecha_operacional, self.hora_operacional, self.cuarto_hora

    def with_hora_mes_operacional(self, value: int) -> OperationalInterval:
        return replace(self, hora_mes_operacional=value)

    def to_output_fields(self) -> dict[str, Any]:
        return {
            "fecha_operacional": self.fecha_operacional,
            "hora_operacional": self.hora_operacional,
            "cuarto_hora": self.cuarto_hora,
            "intervalo_operacional": self.intervalo_operacional,
            "hora_mes_operacional": self.hora_mes_operacional,
            "timestamp_referencia": self.timestamp_referencia,
            "timestamp_referencia_ambigua": self.timestamp_referencia_ambigua,
        }


@dataclass(frozen=True, slots=True)
class OperationalDayProfile:
    fecha_operacional: str
    operational_hours: tuple[int, ...]
    operational_hour_count: int
    interval_count: int
    missing_quarter_count: int
    profile: str

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["operational_hours"] = list(self.operational_hours)
        return payload


def _parse_int(value: Any, *, field_name: str) -> int:
    if isinstance(value, bool):
        raise CalendarError(f"{field_name} inválido: {value!r}.")
    text = str(value).strip().replace(",", ".")
    try:
        number = float(text)
    except ValueError as exc:
        raise CalendarError(f"{field_name} no numérico: {value!r}.") from exc
    if not number.is_integer():
        raise CalendarError(f"{field_name} debe ser entero: {value!r}.")
    return int(number)


def parse_operational_date(value: Any) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value

    text = str(value).strip()
    if not text:
        raise CalendarError("fecha_operacional vacía.")

    if "T" in text or ":" in text:
        try:
            return datetime.fromisoformat(text.replace("Z", "")).date()
        except ValueError:
            pass

    for fmt in (
        "%Y%m%d",
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%Y/%m/%d",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
    ):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise CalendarError(f"No se pudo interpretar fecha_operacional: {value!r}.")


def parse_operational_hour(value: Any, *, allow_hour_25: bool = True) -> int:
    hour = _parse_int(value, field_name="hora_operacional")
    maximum = MAX_OPERATIONAL_HOUR if allow_hour_25 else 24
    if not 1 <= hour <= maximum:
        raise CalendarError(f"hora_operacional fuera de rango 1..{maximum}: {hour}.")
    return hour


def parse_quarter_hour(value: Any) -> int:
    quarter = _parse_int(value, field_name="cuarto_hora")
    if quarter not in VALID_QUARTER_HOURS:
        raise CalendarError(
            f"cuarto_hora inválido: {quarter}. Valores válidos: {sorted(VALID_QUARTER_HOURS)}."
        )
    return quarter


def build_intervalo_operacional(
    fecha_operacional: Any,
    hora_operacional: Any,
    cuarto_hora: Any,
) -> str:
    operational_date = parse_operational_date(fecha_operacional)
    hour = parse_operational_hour(hora_operacional)
    quarter = parse_quarter_hour(cuarto_hora)
    return f"{operational_date:%Y%m%d}_{hour:02d}_{quarter}"


def build_timestamp_reference(
    fecha_operacional: Any,
    hora_operacional: Any,
    cuarto_hora: Any,
) -> tuple[str, bool]:
    """Construye un timestamp auxiliar; la hora 25 queda marcada como ambigua."""

    operational_date = parse_operational_date(fecha_operacional)
    hour = parse_operational_hour(hora_operacional)
    quarter = parse_quarter_hour(cuarto_hora)
    if hour > 24:
        return "", True
    timestamp = datetime.combine(operational_date, datetime.min.time()) + timedelta(
        hours=hour - 1,
        minutes=(quarter - 1) * 15,
    )
    return timestamp.isoformat(timespec="minutes"), False


def from_components(
    fecha_operacional: Any,
    hora_operacional: Any,
    cuarto_hora: Any,
    *,
    source: str = "operational_fields",
    hora_mes_operacional: int | None = None,
) -> OperationalInterval:
    operational_date = parse_operational_date(fecha_operacional)
    hour = parse_operational_hour(hora_operacional)
    quarter = parse_quarter_hour(cuarto_hora)
    timestamp, ambiguous = build_timestamp_reference(operational_date, hour, quarter)
    return OperationalInterval(
        fecha_operacional=operational_date.isoformat(),
        hora_operacional=hour,
        cuarto_hora=quarter,
        intervalo_operacional=build_intervalo_operacional(operational_date, hour, quarter),
        timestamp_referencia=timestamp,
        timestamp_referencia_ambigua=ambiguous,
        hora_mes_operacional=hora_mes_operacional,
        source=source,
    )


def from_row(
    row: Mapping[str, Any],
    *,
    source: str = "row",
    aliases: Mapping[str, Sequence[str]] | None = None,
) -> OperationalInterval:
    alias_map = aliases or {
        "fecha_operacional": ("fecha_operacional", "fecha", "fecha_medicion", "Fecha_Medicion"),
        "hora_operacional": ("hora_operacional", "hora", "Hora"),
        "cuarto_hora": ("cuarto_hora", "Cuarto de Hora", "cuarto_de_hora"),
        "hora_mes_operacional": ("hora_mes_operacional", "hora_correlativo"),
    }
    date_value = get_first(row, alias_map["fecha_operacional"])
    hour_value = get_first(row, alias_map["hora_operacional"])
    quarter_value = get_first(row, alias_map["cuarto_hora"])
    hour_month_value = get_first(row, alias_map["hora_mes_operacional"], default="")
    hour_month = (
        None
        if str(hour_month_value).strip() == ""
        else _parse_int(
            hour_month_value,
            field_name="hora_mes_operacional",
        )
    )
    return from_components(
        date_value,
        hour_value,
        quarter_value,
        source=source,
        hora_mes_operacional=hour_month,
    )


def operational_sort_key(interval: OperationalInterval) -> tuple[str, int, int]:
    return interval.interval_key


def build_hora_mes_operacional_map(
    intervals: Iterable[OperationalInterval],
) -> dict[tuple[str, int], int]:
    hours = sorted({interval.hour_key for interval in intervals})
    return {key: index for index, key in enumerate(hours, start=1)}


def assign_hora_mes_operacional(
    intervals: Iterable[OperationalInterval],
) -> list[OperationalInterval]:
    interval_list = list(intervals)
    mapping = build_hora_mes_operacional_map(interval_list)
    return [
        interval.with_hora_mes_operacional(mapping[interval.hour_key]) for interval in interval_list
    ]


def _profile_name(hour_count: int) -> str:
    if hour_count == 23:
        return "23h_day"
    if hour_count == 24:
        return "24h_day"
    if hour_count == 25:
        return "25h_day"
    return "non_standard_day"


def _expected_interval_count(expected_profile: Mapping[str, Any]) -> Any:
    return expected_profile.get("expected_15min_intervals_per_zone") or expected_profile.get(
        "expected_15min_intervals"
    )


def calendar_metrics_from_rows(
    rows: Iterable[Mapping[str, Any]],
    *,
    scope_name: str,
    expected_profile: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Construye métricas deduplicando por ``intervalo_operacional``."""

    unique: dict[str, Mapping[str, Any]] = {}
    for row in rows:
        key = str(row.get("intervalo_operacional", "")).strip()
        if key:
            unique[key] = row

    hours_by_day: dict[str, set[int]] = defaultdict(set)
    quarters_by_hour: dict[tuple[str, int], set[int]] = defaultdict(set)
    for row in unique.values():
        day = str(row["fecha_operacional"])
        hour = int(row["hora_operacional"])
        quarter = int(row["cuarto_hora"])
        hours_by_day[day].add(hour)
        quarters_by_hour[(day, hour)].add(quarter)

    profiles: list[OperationalDayProfile] = []
    profile_counts: Counter[str] = Counter()
    hour_distribution: Counter[str] = Counter()
    missing_quarters = 0

    for day in sorted(hours_by_day):
        hours = tuple(sorted(hours_by_day[day]))
        profile = _profile_name(len(hours))
        profile_counts[profile] += 1
        hour_distribution[str(len(hours))] += 1
        interval_count = sum(len(quarters_by_hour[(day, hour)]) for hour in hours)
        day_missing = sum(
            len(VALID_QUARTER_HOURS - quarters_by_hour[(day, hour)]) for hour in hours
        )
        missing_quarters += day_missing
        profiles.append(
            OperationalDayProfile(
                fecha_operacional=day,
                operational_hours=hours,
                operational_hour_count=len(hours),
                interval_count=interval_count,
                missing_quarter_count=day_missing,
                profile=profile,
            )
        )

    unique_hours = sum(len(hours) for hours in hours_by_day.values())
    metrics: dict[str, Any] = {
        "scope_name": scope_name,
        "calendar_model": "operational_calendar",
        "primary_interval_key": "intervalo_operacional",
        "timestamp_policy": "auxiliary_only",
        "unique_operational_hours": unique_hours,
        "unique_operational_15min_intervals": len(unique),
        "day_count": len(hours_by_day),
        "day_profile_counts": dict(sorted(profile_counts.items())),
        "day_hour_distribution": dict(sorted(hour_distribution.items())),
        "missing_quarter_count": missing_quarters,
        "has_23h_day": profile_counts.get("23h_day", 0) > 0,
        "has_25h_day": profile_counts.get("25h_day", 0) > 0,
        "day_profiles": [profile.to_dict() for profile in profiles],
    }
    if expected_profile:
        expected_hours = expected_profile.get("expected_operational_hours")
        expected_intervals = _expected_interval_count(expected_profile)
        metrics.update(
            {
                "expected_month_profile": dict(expected_profile),
                "expected_operational_hours": expected_hours,
                "expected_15min_intervals": expected_intervals,
                "expected_operational_hours_match": expected_hours is None
                or unique_hours == int(expected_hours),
                "expected_15min_intervals_match": expected_intervals is None
                or len(unique) == int(expected_intervals),
            }
        )
    metrics["validation_issues"] = calendar_issues(metrics)
    return metrics


def calendar_metrics_from_qh(
    observed_qh: set[int],
    *,
    month_index: Mapping[int, Mapping[str, Any]],
    scope_name: str,
    expected_profile: Mapping[str, Any] | None,
) -> dict[str, Any]:
    rows = [month_index[qh] for qh in observed_qh if qh in month_index]
    return calendar_metrics_from_rows(
        rows,
        scope_name=scope_name,
        expected_profile=expected_profile,
    )


calendar_metrics_from_interval_rows = calendar_metrics_from_rows
calendar_metrics_from_interval_metas = calendar_metrics_from_rows


def expected_profile_for_period(
    config: Mapping[str, Any],
    period: str,
) -> dict[str, Any] | None:
    yyyymm = parse_period(period).yyyymm
    profiles = config.get("expected_month_profiles")
    if isinstance(profiles, Mapping) and isinstance(profiles.get(yyyymm), Mapping):
        return dict(profiles[yyyymm])
    calendar_model = config.get("calendar_model")
    if isinstance(calendar_model, Mapping):
        nested = calendar_model.get("expected_month_profiles")
        if isinstance(nested, Mapping) and isinstance(nested.get(yyyymm), Mapping):
            return dict(nested[yyyymm])
    return None


def calendar_issues(metrics: Mapping[str, Any]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    expected = metrics.get("expected_month_profile")
    if isinstance(expected, Mapping):
        expected_hours = expected.get("expected_operational_hours")
        expected_intervals = _expected_interval_count(expected)
        if expected_hours is not None and int(metrics["unique_operational_hours"]) != int(
            expected_hours
        ):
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
        if expected_intervals is not None and int(
            metrics["unique_operational_15min_intervals"]
        ) != int(expected_intervals):
            issues.append(
                {
                    "severity": "ERROR",
                    "code": "EXPECTED_15MIN_INTERVAL_COUNT_MISMATCH",
                    "message": (
                        "Intervalos 15min observados="
                        f"{metrics['unique_operational_15min_intervals']} "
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
        issue for issue in issues if str(issue.get("severity", "")).upper() in {"ERROR", "CRITICAL"}
    ]
    if critical:
        details = "; ".join(str(issue.get("message", issue)) for issue in critical)
        raise CalendarValidationError(f"Validación de calendario operacional fallida: {details}")


raise_on_critical_issues = raise_if_critical


def calendar_validation_row(metrics: Mapping[str, Any]) -> dict[str, Any]:
    issues = metrics.get("validation_issues", [])
    expected = metrics.get("expected_month_profile", {})
    expected_hours: Any = ""
    expected_intervals: Any = ""
    if isinstance(expected, Mapping):
        expected_hours = expected.get("expected_operational_hours", "")
        expected_intervals = _expected_interval_count(expected) or ""
    return {
        "scope_name": metrics.get("scope_name", ""),
        "calendar_model": metrics.get("calendar_model", ""),
        "unique_operational_hours": metrics.get("unique_operational_hours", ""),
        "unique_operational_15min_intervals": metrics.get("unique_operational_15min_intervals", ""),
        "day_count": metrics.get("day_count", ""),
        "day_hour_distribution": json.dumps(
            metrics.get("day_hour_distribution", {}), ensure_ascii=False
        ),
        "day_profile_counts": json.dumps(metrics.get("day_profile_counts", {}), ensure_ascii=False),
        "missing_quarter_count": metrics.get("missing_quarter_count", ""),
        "expected_operational_hours": expected_hours,
        "expected_15min_intervals": expected_intervals,
        "validation_status": "OK" if not issues else "ERROR",
        "validation_issues": json.dumps(issues, ensure_ascii=False),
    }


__all__ = [
    "MAX_OPERATIONAL_HOUR",
    "VALID_QUARTER_HOURS",
    "OperationalDayProfile",
    "OperationalInterval",
    "assign_hora_mes_operacional",
    "build_hora_mes_operacional_map",
    "build_intervalo_operacional",
    "build_timestamp_reference",
    "calendar_issues",
    "calendar_metrics_from_interval_metas",
    "calendar_metrics_from_interval_rows",
    "calendar_metrics_from_qh",
    "calendar_metrics_from_rows",
    "calendar_validation_row",
    "expected_profile_for_period",
    "from_components",
    "from_row",
    "operational_sort_key",
    "parse_operational_date",
    "parse_operational_hour",
    "parse_quarter_hour",
    "raise_if_critical",
    "raise_on_critical_issues",
]
