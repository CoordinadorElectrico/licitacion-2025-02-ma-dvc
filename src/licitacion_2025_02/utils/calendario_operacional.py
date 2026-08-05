"""Compatibilidad temporal para imports históricos de calendario operacional.

La implementación canónica vive en :mod:`licitacion_2025_02.domain.calendar`.
Este módulo no contiene lógica propia de cálculo y se retirará del paquete
productivo cuando finalice la migración de compatibilidad de ``v0.4.0``.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

from ..domain.calendar import (
    MAX_OPERATIONAL_HOUR,
    OperationalDayProfile,
    OperationalInterval,
    VALID_QUARTER_HOURS,
    assign_hora_mes_operacional,
    build_hora_mes_operacional_map,
    build_intervalo_operacional,
    build_timestamp_reference,
    calendar_issues,
    calendar_metrics_from_rows,
    expected_profile_for_period,
    from_components,
    from_row,
    operational_sort_key,
    parse_operational_date,
    parse_operational_hour,
    parse_quarter_hour,
    raise_if_critical,
    raise_on_critical_issues,
)
from ..domain.period import parse_period as _parse_period
from ..infrastructure.config import load_json_object
from ..infrastructure.csv_io import get_first, normalize_header, normalize_text, normalized_row

DEFAULT_FIELD_ALIASES: dict[str, tuple[str, ...]] = {
    "fecha_operacional": ("fecha_operacional", "fecha", "fecha_medicion"),
    "hora_operacional": ("hora_operacional", "hora"),
    "hora_mes_operacional": ("hora_mes_operacional", "hora_correlativo"),
    "cuarto_hora": ("cuarto_hora", "cuarto de hora", "cuarto_de_hora"),
    "timestamp": ("timestamp_intervalo", "timestamp_referencia", "timestamp"),
}


def get_first_by_alias(
    row: Mapping[str, Any],
    alias_name: str,
    *,
    aliases: Mapping[str, Sequence[str]] | None = None,
    default: Any = "",
) -> Any:
    return get_first(row, (aliases or DEFAULT_FIELD_ALIASES).get(alias_name, ()), default=default)


def parse_int(value: Any, *, field_name: str) -> int:
    text = str(value).strip().replace(",", ".")
    try:
        number = float(text)
    except ValueError as exc:
        raise ValueError(f"{field_name} no numérico: {value!r}") from exc
    if not number.is_integer():
        raise ValueError(f"{field_name} debe ser entero: {value!r}")
    return int(number)


def parse_period(period: str) -> tuple[int, int, str]:
    parsed = _parse_period(period)
    return parsed.year, parsed.month, parsed.yyyymm


def parse_timestamp_reference(value: Any) -> datetime:
    text = str(value).strip().replace("Z", "")
    if not text:
        raise ValueError("timestamp vacío.")
    try:
        return datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"No se pudo parsear timestamp: {value!r}") from exc


def compact_date(value: date) -> str:
    return value.strftime("%Y%m%d")


def format_operational_date(value: date) -> str:
    return value.isoformat()


def from_timestamp(value: Any, *, source: str = "timestamp") -> OperationalInterval:
    timestamp = parse_timestamp_reference(value)
    quarter = (timestamp.minute // 15) + 1
    return from_components(
        timestamp.date(),
        timestamp.hour + 1,
        quarter,
        source=source,
    )


def enrich_rows_with_operational_calendar(
    rows: Iterable[Mapping[str, Any]],
    *,
    aliases: Mapping[str, Sequence[str]] | None = None,
    source: str = "row",
) -> tuple[list[dict[str, Any]], list[OperationalInterval]]:
    raw_rows = [dict(row) for row in rows]
    intervals = assign_hora_mes_operacional(
        from_row(row, aliases=aliases, source=source) for row in raw_rows
    )
    enriched: list[dict[str, Any]] = []
    for row, interval in zip(raw_rows, intervals, strict=True):
        enriched.append({**row, **interval.to_output_fields()})
    return enriched, intervals


def interval_key_from_row(row: Mapping[str, Any]) -> str:
    existing = str(row.get("intervalo_operacional", "")).strip()
    return existing or from_row(row).intervalo_operacional


def find_duplicate_operational_keys(
    rows: Iterable[Mapping[str, Any]],
    *,
    scope_fields: Sequence[str] | None = None,
) -> list[dict[str, Any]]:
    fields = list(scope_fields or [])
    counter: Counter[tuple[Any, ...]] = Counter()
    for row in rows:
        counter[tuple([*(row.get(field, "") for field in fields), interval_key_from_row(row)])] += 1
    duplicates: list[dict[str, Any]] = []
    for key, count in sorted(counter.items()):
        if count <= 1:
            continue
        payload = {field: key[index] for index, field in enumerate(fields)}
        payload.update({"intervalo_operacional": key[-1], "count": count})
        duplicates.append(payload)
    return duplicates


def load_operational_calendar_config(path: Path) -> dict[str, Any]:
    return load_json_object(path)


def validate_metrics_against_expected_profile(
    metrics: Mapping[str, Any],
) -> list[dict[str, Any]]:
    return calendar_issues(metrics)


def build_calendar_metrics(
    intervals: Iterable[OperationalInterval],
    *,
    scope_name: str = "",
    expected_month_profile: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    return calendar_metrics_from_rows(
        (interval.to_output_fields() for interval in intervals),
        scope_name=scope_name,
        expected_profile=expected_month_profile,
    )


def month_metrics_from_rows(
    rows: Iterable[Mapping[str, Any]],
    *,
    period: str | None = None,
    config: Mapping[str, Any] | None = None,
    scope_name: str = "",
    aliases: Mapping[str, Sequence[str]] | None = None,
) -> dict[str, Any]:
    expected = expected_profile_for_period(config, period) if period and config else None
    return calendar_metrics_from_rows(
        (
            from_row(row, aliases=aliases, source=scope_name or "row").to_output_fields()
            for row in rows
        ),
        scope_name=scope_name,
        expected_profile=expected,
    )


__all__ = [
    "DEFAULT_FIELD_ALIASES",
    "MAX_OPERATIONAL_HOUR",
    "OperationalDayProfile",
    "OperationalInterval",
    "VALID_QUARTER_HOURS",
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
    "parse_int",
    "parse_operational_date",
    "parse_operational_hour",
    "parse_period",
    "parse_quarter_hour",
    "parse_timestamp_reference",
    "raise_if_critical",
    "raise_on_critical_issues",
    "validate_metrics_against_expected_profile",
]
