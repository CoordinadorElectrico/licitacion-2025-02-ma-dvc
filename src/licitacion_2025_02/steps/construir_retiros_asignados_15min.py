#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple

from licitacion_2025_02.application.artifact_adapters import (
    assigned_withdrawal_from_mapping,
)
from licitacion_2025_02.application.project_configuration import (
    load_project_configuration,
)
from licitacion_2025_02.application.run_context import utc_now_iso
from licitacion_2025_02.domain.artifacts import RetiroAsignadoIntervalV2
from licitacion_2025_02.domain.allocation import calculate_assignment
from licitacion_2025_02.domain.units import DecimalLike
from licitacion_2025_02.domain.calendar import (
    calendar_issues,
    calendar_metrics_from_qh,
    expected_profile_for_period,
    raise_if_critical,
)
from licitacion_2025_02.domain.period import period_ids, year_month as period_year_month
from licitacion_2025_02.infrastructure.config import (
    load_calendar_config,
    load_json,
    write_json_atomic,
)
from licitacion_2025_02.infrastructure.csv_io import csv_encoding, parse_float
from licitacion_2025_02.infrastructure.logging import configure_logging
from licitacion_2025_02.infrastructure.paths import find_project_root, resolve_path


LOGGER = logging.getLogger("dvc_build_15min")


DATE_TIME_RE = re.compile(
    r"^\s*"
    r"(?P<date>\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4})"
    r"(?:[ T]+(?P<hour>\d{1,2})(?::(?P<minute>\d{1,2})(?::(?P<second>\d{1,2}))?)?)?"
    r"\s*$"
)

OUTPUT_FIELDS = list(RetiroAsignadoIntervalV2.csv_fields())

DIAGNOSTIC_FIELDS = [
    "motivo",
    "nombre_barra",
    "tension",
    "clave",
    "Cuarto de Hora",
    "Fecha_Medicion",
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
    "descripcion",
    "medida_3",
    "Zona",
    "Nombre_Corto",
    "detalle",
]


def normalize(value: Any) -> str:
    return str(value).strip().upper()


def parse_optional_int(value: Any) -> Optional[int]:
    text = str(value).strip().replace(",", ".")
    if text == "":
        return None

    try:
        return int(float(text))
    except ValueError:
        return None


def require_columns(fieldnames: List[str], required: set[str], *, source_name: str) -> None:
    missing = required - set(fieldnames)
    if missing:
        raise ValueError(
            f"Faltan columnas requeridas en {source_name}: {sorted(missing)} | "
            f"Columnas detectadas: {fieldnames}"
        )


def open_csv_reader(path: Path, *, delimiter: str, encoding: str) -> csv.DictReader:
    file = path.open("r", encoding=csv_encoding(encoding), errors="replace", newline="")
    reader = csv.DictReader(file, delimiter=delimiter)
    reader._file_handle = file  # type: ignore[attr-defined]
    return reader


def close_csv_reader(reader: csv.DictReader) -> None:
    file = getattr(reader, "_file_handle", None)
    if file is not None:
        file.close()


def load_master(path: Path, delimiter: str = ";") -> Dict[str, Dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"No existe maestro de propietarios objetivo: {path}")

    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as file:
        reader = csv.DictReader(file, delimiter=delimiter)

        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado del maestro: {path}")

        required = {"nombre_corto", "zona_licitacion", "metodo_asignacion"}
        require_columns(list(reader.fieldnames), required, source_name=path.name)

        data: Dict[str, Dict[str, str]] = {}

        for row in reader:
            key = normalize(row.get("nombre_corto", ""))
            if not key:
                continue

            zona = str(row.get("zona_licitacion", "")).strip().upper()
            metodo = str(row.get("metodo_asignacion", "")).strip()

            if zona not in {"Z2", "Z3"}:
                raise ValueError(
                    f"Zona de licitación no reconocida en maestro para "
                    f"{row.get('nombre_corto')}: {zona}"
                )

            data[key] = {
                "nombre_corto": str(row.get("nombre_corto", "")).strip(),
                "zona_licitacion": zona,
                "metodo_asignacion": metodo,
            }

    if not data:
        raise ValueError(f"El maestro no contiene propietarios válidos: {path}")

    return data


def load_factors(path: Path, delimiter: str = ";") -> Dict[str, float]:
    if not path.exists():
        raise FileNotFoundError(f"No existe archivo de factores DX: {path}")

    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as file:
        reader = csv.DictReader(file, delimiter=delimiter)

        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado de factores DX: {path}")

        required = {"nombre_corto", "factor_licitacion_2025_02"}
        require_columns(list(reader.fieldnames), required, source_name=path.name)

        data: Dict[str, float] = {}

        for row in reader:
            key = normalize(row.get("nombre_corto", ""))
            if not key:
                continue

            data[key] = parse_float(row.get("factor_licitacion_2025_02", ""))

    if not data:
        raise ValueError(f"El archivo de factores DX no contiene registros válidos: {path}")

    return data


def parse_date_part(value: str) -> date:
    text = value.strip()

    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue

    raise ValueError(f"No se pudo parsear fecha operacional desde: {value!r}")


def month_dates(year: int, month: int) -> List[date]:
    current = date(year, month, 1)

    if month == 12:
        end = date(year + 1, 1, 1)
    else:
        end = date(year, month + 1, 1)

    out: List[date] = []
    while current < end:
        out.append(current)
        current += timedelta(days=1)

    return out


def operational_hours_for_date(
    op_date: date,
    *,
    period: Optional[str],
    calendar_config: Mapping[str, Any],
) -> List[int]:
    default_hours = list(range(1, 25))

    if not period or not calendar_config:
        return default_hours

    yyyymm, _ = period_ids(period)
    events_by_year = calendar_config.get("known_operational_calendar_events", {})
    events = events_by_year.get(str(op_date.year), [])

    if not isinstance(events, list):
        return default_hours

    op_date_str = op_date.isoformat()

    for event in events:
        if not isinstance(event, Mapping):
            continue

        if str(event.get("affected_month", "")) != yyyymm:
            continue

        if str(event.get("operational_date", "")) != op_date_str:
            continue

        event_type = str(event.get("event_type", ""))

        if event_type == "day_with_extra_operational_hour":
            explicit_hours = event.get("expected_operational_hours")
            if isinstance(explicit_hours, list) and explicit_hours:
                return [int(value) for value in explicit_hours]

            expected_day_hours = int(event.get("expected_day_hours", 25))
            return list(range(1, expected_day_hours + 1))

        if event_type == "day_with_missing_operational_hour":
            missing = {
                int(value)
                for value in event.get("expected_missing_operational_hours", [])
                if str(value).strip()
            }
            return [hour for hour in range(1, 25) if hour not in missing]

    return default_hours


def timestamp_reference(
    op_date: date,
    hora_operacional: int,
    cuarto_hora: int,
) -> Tuple[str, str]:
    if hora_operacional > 24:
        return "", "SI"

    ts = datetime(op_date.year, op_date.month, op_date.day) + timedelta(
        hours=hora_operacional - 1,
        minutes=(cuarto_hora - 1) * 15,
    )

    return ts.isoformat(timespec="minutes"), "NO"


def build_month_operational_index(
    *,
    period: str,
    calendar_config: Mapping[str, Any],
) -> Dict[int, Dict[str, Any]]:
    year, month = period_year_month(period)
    out: Dict[int, Dict[str, Any]] = {}
    qh_index = 1
    hora_mes_operacional = 0

    for op_date in month_dates(year, month):
        for hora_operacional in operational_hours_for_date(
            op_date,
            period=period,
            calendar_config=calendar_config,
        ):
            hora_mes_operacional += 1

            for cuarto_hora in (1, 2, 3, 4):
                ts_ref, ts_ambigua = timestamp_reference(
                    op_date,
                    hora_operacional,
                    cuarto_hora,
                )
                fecha_compacta = op_date.strftime("%Y%m%d")
                intervalo_operacional = f"{fecha_compacta}_{hora_operacional:02d}_{cuarto_hora}"

                out[qh_index] = {
                    "fecha": fecha_compacta,
                    "hora": hora_mes_operacional,
                    "cuarto_hora": cuarto_hora,
                    "timestamp_intervalo": ts_ref,
                    "fecha_operacional": op_date.isoformat(),
                    "hora_operacional": hora_operacional,
                    "hora_mes_operacional": hora_mes_operacional,
                    "intervalo_operacional": intervalo_operacional,
                    "timestamp_referencia": ts_ref,
                    "timestamp_referencia_ambigua": ts_ambigua,
                }

                qh_index += 1

    return out


def build_day_operational_index(
    op_date: date,
    *,
    period: Optional[str],
    calendar_config: Mapping[str, Any],
) -> Dict[int, Dict[str, Any]]:
    out: Dict[int, Dict[str, Any]] = {}
    qh_index = 1

    for hora_operacional in operational_hours_for_date(
        op_date,
        period=period,
        calendar_config=calendar_config,
    ):
        for cuarto_hora in (1, 2, 3, 4):
            ts_ref, ts_ambigua = timestamp_reference(op_date, hora_operacional, cuarto_hora)
            fecha_compacta = op_date.strftime("%Y%m%d")
            intervalo_operacional = f"{fecha_compacta}_{hora_operacional:02d}_{cuarto_hora}"

            out[qh_index] = {
                "fecha": fecha_compacta,
                "hora": "",
                "cuarto_hora": cuarto_hora,
                "timestamp_intervalo": ts_ref,
                "fecha_operacional": op_date.isoformat(),
                "hora_operacional": hora_operacional,
                "hora_mes_operacional": "",
                "intervalo_operacional": intervalo_operacional,
                "timestamp_referencia": ts_ref,
                "timestamp_referencia_ambigua": ts_ambigua,
            }

            qh_index += 1

    return out


def detect_quarter_hour_mode_from_file(
    path: Path,
    *,
    delimiter: str,
    encoding: str,
) -> Tuple[str, Dict[str, Any]]:
    reader = open_csv_reader(path, delimiter=delimiter, encoding=encoding)

    try:
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado de retiros 15min: {path}")

        qh_values: Set[int] = set()
        has_timestamp_hour = False
        row_count = 0

        for row in reader:
            row_count += 1

            qh = parse_optional_int(row.get("Cuarto de Hora", ""))
            if qh is not None:
                qh_values.add(qh)

            fecha_text = str(row.get("Fecha_Medicion", "")).strip()
            match = DATE_TIME_RE.match(fecha_text)
            if match and match.group("hour") is not None:
                has_timestamp_hour = True

        if not qh_values:
            return "unknown", {
                "row_count": row_count,
                "qh_min": None,
                "qh_max": None,
                "qh_distinct": 0,
                "has_timestamp_hour": has_timestamp_hour,
            }

        qh_min = min(qh_values)
        qh_max = max(qh_values)

        if qh_max > 100:
            mode = "monthly_index"
        elif qh_max > 4:
            mode = "daily_index"
        elif has_timestamp_hour:
            mode = "timestamp_plus_quarter"
        else:
            mode = "daily_index"

        return mode, {
            "row_count": row_count,
            "qh_min": qh_min,
            "qh_max": qh_max,
            "qh_distinct": len(qh_values),
            "has_timestamp_hour": has_timestamp_hour,
        }
    finally:
        close_csv_reader(reader)


def interval_metadata_from_row(
    row: Mapping[str, Any],
    *,
    quarter_hour_mode: str,
    month_index: Optional[Dict[int, Dict[str, Any]]],
    period: Optional[str],
    calendar_config: Mapping[str, Any],
) -> Dict[str, Any]:
    qh = parse_optional_int(row.get("Cuarto de Hora", ""))

    if qh is None:
        raise ValueError(f"Cuarto de Hora inválido: {row.get('Cuarto de Hora')!r}")

    if quarter_hour_mode == "monthly_index":
        if month_index is None:
            raise ValueError("No existe índice mensual operacional.")
        if qh not in month_index:
            raise ValueError(f"Cuarto de Hora fuera del índice mensual operacional: {qh}")
        return month_index[qh]

    fecha_text = str(row.get("Fecha_Medicion", "")).strip()
    match = DATE_TIME_RE.match(fecha_text)

    if not match:
        raise ValueError(f"Fecha_Medicion inválida: {fecha_text!r}")

    op_date = parse_date_part(match.group("date"))

    if quarter_hour_mode == "daily_index":
        day_index = build_day_operational_index(
            op_date,
            period=period,
            calendar_config=calendar_config,
        )

        if qh not in day_index:
            raise ValueError(f"Cuarto de Hora diario fuera de rango: {qh}")

        return day_index[qh]

    hour_text = match.group("hour")
    minute_text = match.group("minute")

    if hour_text is None:
        raise ValueError(f"Fecha_Medicion sin hora: {fecha_text!r}")

    hour = int(hour_text)
    minute = int(minute_text) if minute_text is not None else 0

    if qh in {1, 2, 3, 4}:
        cuarto_hora = qh
    elif minute in {0, 15, 30, 45}:
        cuarto_hora = (minute // 15) + 1
    else:
        raise ValueError(f"No se pudo determinar cuarto_hora para {fecha_text!r}")

    if 0 <= hour <= 23:
        hora_operacional = hour + 1
    elif hour in {24, 25}:
        hora_operacional = hour
    else:
        raise ValueError(f"Hora fuera de rango: {fecha_text!r}")

    ts_ref, ts_ambigua = timestamp_reference(op_date, hora_operacional, cuarto_hora)
    fecha_compacta = op_date.strftime("%Y%m%d")
    intervalo_operacional = f"{fecha_compacta}_{hora_operacional:02d}_{cuarto_hora}"

    return {
        "fecha": fecha_compacta,
        "hora": "",
        "cuarto_hora": cuarto_hora,
        "timestamp_intervalo": ts_ref,
        "fecha_operacional": op_date.isoformat(),
        "hora_operacional": hora_operacional,
        "hora_mes_operacional": "",
        "intervalo_operacional": intervalo_operacional,
        "timestamp_referencia": ts_ref,
        "timestamp_referencia_ambigua": ts_ambigua,
    }


def build_output_row(
    *,
    source_row: Dict[str, Any],
    factor: float,
    zona_licitacion: str,
    metodo_asignacion: str,
    interval_meta: Mapping[str, Any],
    period: str,
    factor_tolerance: DecimalLike = "1e-9",
) -> Dict[str, Any]:
    assignment = calculate_assignment(
        source_row.get("medida_3", ""),
        str(factor),
        tolerance=factor_tolerance,
    )

    record = assigned_withdrawal_from_mapping(
        {
            **dict(interval_meta),
            "periodo": period,
            "zona": zona_licitacion,
            "nombre_barra_retiro": str(
                source_row.get("nombre_barra", "")
            ).strip(),
            "tension_retiro_kv": str(source_row.get("tension", "")).strip(),
            "clave": str(source_row.get("clave", "")).strip(),
            "nombre_corto": str(source_row.get("Nombre_Corto", "")).strip(),
            "descripcion": str(source_row.get("descripcion", "")).strip(),
            "metodo_asignacion": metodo_asignacion,
            "factor_asignacion": assignment.assignment_factor,
            "energia_retiro_original_kwh": assignment.source_energy_kwh,
            "energia_asignada_kwh": assignment.assigned_energy_kwh,
            "fecha_medicion_origen": str(
                source_row.get("Fecha_Medicion", "")
            ).strip(),
            "Cuarto de Hora": str(
                source_row.get("Cuarto de Hora", "")
            ).strip(),
            "zona_balance_origen": str(source_row.get("Zona", "")).strip(),
        },
        period=period,
    )
    return record.to_csv_row()



def diagnostic_row(
    source_row: Dict[str, Any],
    motivo: str,
    *,
    detalle: str = "",
    interval_meta: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    meta = dict(interval_meta or {})

    return {
        "motivo": motivo,
        "nombre_barra": str(source_row.get("nombre_barra", "")).strip(),
        "tension": str(source_row.get("tension", "")).strip(),
        "clave": str(source_row.get("clave", "")).strip(),
        "Cuarto de Hora": str(source_row.get("Cuarto de Hora", "")).strip(),
        "Fecha_Medicion": str(source_row.get("Fecha_Medicion", "")).strip(),
        "fecha": meta.get("fecha", ""),
        "hora": meta.get("hora", ""),
        "cuarto_hora": meta.get("cuarto_hora", ""),
        "timestamp_intervalo": meta.get("timestamp_intervalo", ""),
        "fecha_operacional": meta.get("fecha_operacional", ""),
        "hora_operacional": meta.get("hora_operacional", ""),
        "hora_mes_operacional": meta.get("hora_mes_operacional", ""),
        "intervalo_operacional": meta.get("intervalo_operacional", ""),
        "timestamp_referencia": meta.get("timestamp_referencia", ""),
        "timestamp_referencia_ambigua": meta.get("timestamp_referencia_ambigua", ""),
        "descripcion": str(source_row.get("descripcion", "")).strip(),
        "medida_3": str(source_row.get("medida_3", "")).strip(),
        "Zona": str(source_row.get("Zona", "")).strip(),
        "Nombre_Corto": str(source_row.get("Nombre_Corto", "")).strip(),
        "detalle": detalle,
    }


def tmp_path_for(path: Path) -> Path:
    return path.with_name(path.name + ".tmp")


def cleanup_tmp(paths: List[Path]) -> None:
    for path in paths:
        try:
            if path.exists():
                path.unlink()
        except OSError:
            LOGGER.warning("No se pudo eliminar temporal: %s", path)


def replace_tmp(tmp_path: Path, final_path: Path) -> None:
    final_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path.replace(final_path)


def construir_retiros_asignados_15min(
    *,
    retiros_15min_path: Path,
    master_map: Dict[str, Dict[str, str]],
    factors_map: Dict[str, float],
    output_z2_path: Path,
    output_z3_path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
    diagnostic_path: Optional[Path] = None,
    summary_path: Optional[Path] = None,
    manifest_path: Optional[Path] = None,
    config_path: Optional[Path] = None,
    calendar_config_path: Optional[Path] = None,
    calendar_config: Optional[Dict[str, Any]] = None,
    master_path: Optional[Path] = None,
    factors_path: Optional[Path] = None,
    period: Optional[str] = None,
    factor_tolerance: DecimalLike = "1e-9",
    contract_id: Optional[str] = None,
    contract_config_path: Optional[Path] = None,
    log_every: int = 1_000_000,
) -> Dict[str, Any]:
    if not retiros_15min_path.exists():
        raise FileNotFoundError(f"No existe archivo de retiros 15min: {retiros_15min_path}")

    if not period:
        raise ValueError("Se requiere period para construir calendario operacional mensual.")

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
    }

    calendar_config = calendar_config or {}
    expected_profile = expected_profile_for_period(calendar_config, period)

    quarter_hour_mode, qh_detection = detect_quarter_hour_mode_from_file(
        retiros_15min_path,
        delimiter=delimiter,
        encoding=encoding,
    )
    LOGGER.info("Modo detectado para Cuarto de Hora: %s", quarter_hour_mode)
    LOGGER.info("Diagnóstico Cuarto de Hora: %s", qh_detection)

    if quarter_hour_mode != "monthly_index":
        LOGGER.warning(
            "Modo %s detectado. El flujo productivo espera preferentemente monthly_index.",
            quarter_hour_mode,
        )

    month_index = build_month_operational_index(
        period=period,
        calendar_config=calendar_config,
    )

    z2_tmp_path = tmp_path_for(output_z2_path)
    z3_tmp_path = tmp_path_for(output_z3_path)
    diagnostic_tmp_path = tmp_path_for(diagnostic_path) if diagnostic_path else None
    tmp_paths = [z2_tmp_path, z3_tmp_path] + ([diagnostic_tmp_path] if diagnostic_tmp_path else [])

    total_rows_read = 0
    total_rows_output_z2 = 0
    total_rows_output_z3 = 0
    diagnostic_rows_count = 0

    total_energy_original = 0.0
    total_energy_assigned_z2 = 0.0
    total_energy_assigned_z3 = 0.0

    invalid_interval_counter: Counter[str] = Counter()
    quarter_counter: Counter[str] = Counter()
    factor_counter: Counter[str] = Counter()

    observed_qh_input: Set[int] = set()
    observed_qh_z2: Set[int] = set()
    observed_qh_z3: Set[int] = set()

    owner_stats: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {
            "rows": 0,
            "keys": set(),
            "energy_original": 0.0,
            "energy_assigned": 0.0,
        }
    )
    zone_stats: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {
            "rows": 0,
            "keys": set(),
            "energy_original": 0.0,
            "energy_assigned": 0.0,
        }
    )

    try:
        reader = open_csv_reader(retiros_15min_path, delimiter=delimiter, encoding=encoding)

        try:
            if reader.fieldnames is None:
                raise ValueError(f"No se pudo leer encabezado de retiros 15min: {retiros_15min_path}")

            require_columns(list(reader.fieldnames), required_cols, source_name=retiros_15min_path.name)

            output_z2_path.parent.mkdir(parents=True, exist_ok=True)
            output_z3_path.parent.mkdir(parents=True, exist_ok=True)
            if diagnostic_tmp_path:
                diagnostic_tmp_path.parent.mkdir(parents=True, exist_ok=True)

            with z2_tmp_path.open("w", encoding="utf-8", newline="") as z2_file, \
                z3_tmp_path.open("w", encoding="utf-8", newline="") as z3_file:

                z2_writer = csv.DictWriter(
                    z2_file,
                    fieldnames=OUTPUT_FIELDS,
                    delimiter=delimiter,
                    extrasaction="raise",
                )
                z3_writer = csv.DictWriter(
                    z3_file,
                    fieldnames=OUTPUT_FIELDS,
                    delimiter=delimiter,
                    extrasaction="raise",
                )

                z2_writer.writeheader()
                z3_writer.writeheader()

                diagnostic_file = None
                diagnostic_writer = None

                try:
                    if diagnostic_tmp_path:
                        diagnostic_file = diagnostic_tmp_path.open("w", encoding="utf-8", newline="")
                        diagnostic_writer = csv.DictWriter(
                            diagnostic_file,
                            fieldnames=DIAGNOSTIC_FIELDS,
                            delimiter=delimiter,
                            extrasaction="ignore",
                        )
                        diagnostic_writer.writeheader()

                    for row in reader:
                        total_rows_read += 1

                        if log_every > 0 and total_rows_read % log_every == 0:
                            LOGGER.info("Procesadas %s filas de retiros 15min...", f"{total_rows_read:,}")

                        qh = parse_optional_int(row.get("Cuarto de Hora", ""))
                        if qh is None:
                            invalid_interval_counter["cuarto_hora_invalido"] += 1
                            diagnostic_rows_count += 1
                            if diagnostic_writer:
                                diagnostic_writer.writerow(
                                    diagnostic_row(
                                        row,
                                        "cuarto_hora_invalido",
                                        detalle=f"Cuarto de Hora={row.get('Cuarto de Hora')!r}",
                                    )
                                )
                            continue

                        quarter_counter[str(qh)] += 1

                        try:
                            interval_meta = interval_metadata_from_row(
                                row,
                                quarter_hour_mode=quarter_hour_mode,
                                month_index=month_index,
                                period=period,
                                calendar_config=calendar_config,
                            )
                        except Exception as exc:
                            invalid_interval_counter["intervalo_operacional_invalido"] += 1
                            diagnostic_rows_count += 1
                            if diagnostic_writer:
                                diagnostic_writer.writerow(
                                    diagnostic_row(
                                        row,
                                        "intervalo_operacional_invalido",
                                        detalle=str(exc),
                                    )
                                )
                            continue

                        observed_qh_input.add(qh)

                        nombre_corto_original = str(row.get("Nombre_Corto", "")).strip()
                        nombre_corto_norm = normalize(nombre_corto_original)
                        clave = str(row.get("clave", "")).strip()

                        if not nombre_corto_norm:
                            diagnostic_rows_count += 1
                            if diagnostic_writer:
                                diagnostic_writer.writerow(
                                    diagnostic_row(
                                        row,
                                        "nombre_corto_vacio",
                                        interval_meta=interval_meta,
                                    )
                                )
                            continue

                        if nombre_corto_norm not in master_map:
                            diagnostic_rows_count += 1
                            if diagnostic_writer:
                                diagnostic_writer.writerow(
                                    diagnostic_row(
                                        row,
                                        "nombre_corto_no_existe_en_maestro",
                                        interval_meta=interval_meta,
                                    )
                                )
                            continue

                        if nombre_corto_norm not in factors_map:
                            diagnostic_rows_count += 1
                            if diagnostic_writer:
                                diagnostic_writer.writerow(
                                    diagnostic_row(
                                        row,
                                        "nombre_corto_no_existe_en_factores_dx",
                                        interval_meta=interval_meta,
                                    )
                                )
                            continue

                        meta = master_map[nombre_corto_norm]
                        zona_licitacion = str(meta["zona_licitacion"]).strip().upper()
                        metodo_asignacion = str(meta["metodo_asignacion"]).strip()
                        factor = float(factors_map[nombre_corto_norm])

                        if zona_licitacion not in {"Z2", "Z3"}:
                            diagnostic_rows_count += 1
                            if diagnostic_writer:
                                diagnostic_writer.writerow(
                                    diagnostic_row(
                                        row,
                                        f"zona_licitacion_no_reconocida_{zona_licitacion}",
                                        interval_meta=interval_meta,
                                    )
                                )
                            continue

                        try:
                            energia_original = parse_float(row.get("medida_3", ""))
                        except ValueError:
                            diagnostic_rows_count += 1
                            if diagnostic_writer:
                                diagnostic_writer.writerow(
                                    diagnostic_row(
                                        row,
                                        "medida_3_no_numerica",
                                        interval_meta=interval_meta,
                                    )
                                )
                            continue

                        energia_asignada = energia_original * factor

                        out_row = build_output_row(
                            source_row=row,
                            factor=factor,
                            zona_licitacion=zona_licitacion,
                            metodo_asignacion=metodo_asignacion,
                            interval_meta=interval_meta,
                            period=period,
                            factor_tolerance=factor_tolerance,
                        )

                        factor_counter[f"{factor:.12f}"] += 1

                        owner_stats[nombre_corto_original]["rows"] += 1
                        owner_stats[nombre_corto_original]["energy_original"] += energia_original
                        owner_stats[nombre_corto_original]["energy_assigned"] += energia_asignada
                        if clave:
                            owner_stats[nombre_corto_original]["keys"].add(clave)

                        zone_stats[zona_licitacion]["rows"] += 1
                        zone_stats[zona_licitacion]["energy_original"] += energia_original
                        zone_stats[zona_licitacion]["energy_assigned"] += energia_asignada
                        if clave:
                            zone_stats[zona_licitacion]["keys"].add(clave)

                        total_energy_original += energia_original

                        if zona_licitacion == "Z2":
                            z2_writer.writerow(out_row)
                            observed_qh_z2.add(qh)
                            total_rows_output_z2 += 1
                            total_energy_assigned_z2 += energia_asignada
                        elif zona_licitacion == "Z3":
                            z3_writer.writerow(out_row)
                            observed_qh_z3.add(qh)
                            total_rows_output_z3 += 1
                            total_energy_assigned_z3 += energia_asignada

                finally:
                    if diagnostic_file is not None:
                        diagnostic_file.close()

        finally:
            close_csv_reader(reader)

        calendar_metrics_input = calendar_metrics_from_qh(
            observed_qh_input,
            month_index=month_index,
            scope_name="input_retiros_licitacion_15min",
            expected_profile=expected_profile,
        )
        calendar_metrics_z2 = calendar_metrics_from_qh(
            observed_qh_z2,
            month_index=month_index,
            scope_name="output_retiros_asignados_15min_Z2",
            expected_profile=expected_profile,
        )
        calendar_metrics_z3 = calendar_metrics_from_qh(
            observed_qh_z3,
            month_index=month_index,
            scope_name="output_retiros_asignados_15min_Z3",
            expected_profile=expected_profile,
        )

        calendar_metrics_input["validation_issues"] = calendar_issues(calendar_metrics_input)
        calendar_metrics_z2["validation_issues"] = calendar_issues(calendar_metrics_z2)
        calendar_metrics_z3["validation_issues"] = calendar_issues(calendar_metrics_z3)

        validation_issues = []
        validation_issues.extend(calendar_metrics_input["validation_issues"])
        validation_issues.extend(calendar_metrics_z2["validation_issues"])
        validation_issues.extend(calendar_metrics_z3["validation_issues"])

        if invalid_interval_counter:
            validation_issues.append(
                {
                    "severity": "ERROR",
                    "code": "INVALID_OPERATIONAL_INTERVAL_ROWS",
                    "message": (
                        "Filas con intervalo operacional inválido: "
                        f"{sum(invalid_interval_counter.values())}."
                    ),
                }
            )

        raise_if_critical(validation_issues)

        replace_tmp(z2_tmp_path, output_z2_path)
        replace_tmp(z3_tmp_path, output_z3_path)
        if diagnostic_tmp_path and diagnostic_path:
            replace_tmp(diagnostic_tmp_path, diagnostic_path)

        summary_owner = {
            owner: {
                "rows": stats["rows"],
                "retiros_unicos": len(stats["keys"]),
                "energy_original": stats["energy_original"],
                "energy_assigned": stats["energy_assigned"],
            }
            for owner, stats in sorted(owner_stats.items())
        }

        summary_zone = {
            zone: {
                "rows": stats["rows"],
                "retiros_unicos": len(stats["keys"]),
                "energy_original": stats["energy_original"],
                "energy_assigned": stats["energy_assigned"],
            }
            for zone, stats in sorted(zone_stats.items())
        }

        summary = {
            "created_at_utc": utc_now_iso(),
            "contract_id": contract_id,
            "methodology": {
                "status": "productive",
                "script_role": "retiros_asignados_quinceminutales",
                "methodology_id": "ma_dvc_15min_valoriza_luego_agrega",
                "engine_component": "allocation",
                "source_granularity": "15min",
                "output_granularity": "15min",
                "calendar_model": "operational_calendar",
                "primary_interval_key": "intervalo_operacional",
                "quarter_hour_mode": quarter_hour_mode,
                "aggregation": "none",
                "assignment_rule": (
                    "medida_3_asignada_15min = medida_3_original_15min "
                    "* factor_licitacion_2025_02"
                ),
                "timestamp_policy": {
                    "timestamp_intervalo": "auxiliary_only",
                    "timestamp_is_primary_key": False,
                },
            },
            "metrics": {
                "total_rows_read_15min": total_rows_read,
                "total_rows_valid_operational_interval": len(observed_qh_input),
                "total_rows_invalid_operational_interval": sum(invalid_interval_counter.values()),
                "total_rows_output_z2": total_rows_output_z2,
                "total_rows_output_z3": total_rows_output_z3,
                "total_rows_output_total": total_rows_output_z2 + total_rows_output_z3,
                "diagnostic_rows": diagnostic_rows_count,
                "total_energy_original": total_energy_original,
                "total_energy_assigned_z2": total_energy_assigned_z2,
                "total_energy_assigned_z3": total_energy_assigned_z3,
                "total_energy_assigned": total_energy_assigned_z2 + total_energy_assigned_z3,
                "quarter_hour_mode": quarter_hour_mode,
                "quarter_hour_detection": qh_detection,
                "quarter_hour_distinct_input": len(observed_qh_input),
                "factor_distribution": dict(sorted(factor_counter.items())),
                "operational_hours_input": calendar_metrics_input["unique_operational_hours"],
                "operational_intervals_input": calendar_metrics_input[
                    "unique_operational_15min_intervals"
                ],
                "operational_hours_z2": calendar_metrics_z2["unique_operational_hours"],
                "operational_intervals_z2": calendar_metrics_z2[
                    "unique_operational_15min_intervals"
                ],
                "operational_hours_z3": calendar_metrics_z3["unique_operational_hours"],
                "operational_intervals_z3": calendar_metrics_z3[
                    "unique_operational_15min_intervals"
                ],
                "day_hour_distribution_input": calendar_metrics_input["day_hour_distribution"],
                "day_hour_distribution_z2": calendar_metrics_z2["day_hour_distribution"],
                "day_hour_distribution_z3": calendar_metrics_z3["day_hour_distribution"],
            },
            "operational_calendar": {
                "calendar_config": str(calendar_config_path) if calendar_config_path else None,
                "expected_month_profile": expected_profile,
                "input": calendar_metrics_input,
                "Z2": calendar_metrics_z2,
                "Z3": calendar_metrics_z3,
            },
            "by_zone": summary_zone,
            "by_owner": summary_owner,
        }

        if summary_path is not None:
            write_json_atomic(summary_path, summary)

        manifest = {
            "created_at_utc": utc_now_iso(),
            "methodology": summary["methodology"],
            "contract": {
                "contract_id": contract_id,
                "config": (
                    str(contract_config_path) if contract_config_path else None
                ),
            },
            "inputs": {
                "retiros_15min": str(retiros_15min_path),
                "master": str(master_path) if master_path else None,
                "factores_dx": str(factors_path) if factors_path else None,
                "config": str(config_path) if config_path else None,
                "calendar_config": (
                    str(calendar_config_path) if calendar_config_path else None
                ),
            },
            "outputs": {
                "z2": str(output_z2_path),
                "z3": str(output_z3_path),
                "diagnostic": str(diagnostic_path) if diagnostic_path else None,
                "summary": str(summary_path) if summary_path else None,
                "manifest": str(manifest_path) if manifest_path else None,
            },
            "schema": {
                "schema_id": RetiroAsignadoIntervalV2.schema_id,
                "schema_version": "2.0.0",
                "artifact_type": (
                    RetiroAsignadoIntervalV2.artifact_type_value.value
                ),
                "output_fields": OUTPUT_FIELDS,
                "diagnostic_fields": DIAGNOSTIC_FIELDS,
            },
            "operational_calendar": summary["operational_calendar"],
            "metrics": summary["metrics"],
        }

        if manifest_path is not None:
            write_json_atomic(manifest_path, manifest)

        return {
            "summary": summary,
            "manifest": manifest,
        }

    except Exception:
        cleanup_tmp(tmp_paths)
        raise


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Construye retiros asignados con granularidad 15min para DVC "
            "usando calendario operacional."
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
    parser.add_argument(
        "--contract-config",
        type=str,
        default=None,
        help=(
            "Ruta al perfil contractual TOML. Default: "
            "config/contracts/licitacion_2025_02.toml"
        ),
    )
    parser.add_argument("--log-level", type=str, default="INFO", help="DEBUG, INFO, WARNING, ERROR")

    return parser


def main() -> None:
    args = build_arg_parser().parse_args()

    configure_logging(args.log_level)

    periodo_input = args.yymm.strip() if args.yymm else args.periodo.strip()
    yyyymm, _ = period_ids(periodo_input)

    repo_root = find_project_root(Path(__file__).resolve().parent)
    contract_config_path = (
        Path(args.contract_config).resolve()
        if args.contract_config
        else (repo_root / "config" / "contracts" / "licitacion_2025_02.toml").resolve()
    )
    project = load_project_configuration(
        repo_root,
        contract_path=contract_config_path,
    )

    config_path = (
        Path(args.config).resolve()
        if args.config
        else (repo_root / "config" / "dvc_transform_retiros.json").resolve()
    )
    cfg = load_json(config_path)
    LOGGER.info("Config cargado: %s", config_path)

    calendar_config_path, calendar_config = load_calendar_config(repo_root)
    LOGGER.info("Calendario operacional: %s", calendar_config_path)

    paths_cfg = cfg.get("paths") or {}
    processed_dir = resolve_path(repo_root, str(paths_cfg.get("processed_dir", "data/processed")))
    inputs_master_dir = resolve_path(repo_root, str(paths_cfg.get("inputs_master_dir", "inputs/master")))

    input_cfg = cfg.get("input") or {}
    retiros_stage_subdir = str(input_cfg.get("retiros_stage_subdir", "retiros")).strip()
    retiros_filename = str(
        input_cfg.get("retiros_filename_template", "retiros_licitacion_15min__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    owners_master_subdir = str(input_cfg.get("owners_master_subdir", "dvc")).strip()
    owners_master_filename = str(
        input_cfg.get("owners_master_filename", "propietarios_objetivo_licitacion_2025_02.csv")
    ).strip()
    delimiter = str(input_cfg.get("delimiter", ";"))
    encoding = str(input_cfg.get("encoding", "utf-8"))

    output_cfg = cfg.get("output") or {}
    domain_subdir = str(output_cfg.get("domain_subdir", "dvc")).strip()
    stage_subdir_asignacion = str(output_cfg.get("stage_subdir_asignacion", "asignacion")).strip()
    stage_subdir_retiros_asignados_15min = str(
        output_cfg.get("stage_subdir_retiros_asignados_15min", "retiros_asignados_15min")
    ).strip()

    factors_filename = str(
        output_cfg.get("factors_filename_template", "factores_asignacion_dx__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    z2_filename = str(
        output_cfg.get("z2_15min_filename_template", "retiros_asignados_15min__z2__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    z3_filename = str(
        output_cfg.get("z3_15min_filename_template", "retiros_asignados_15min__z3__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    diagnostic_filename = str(
        output_cfg.get(
            "incomplete_groups_15min_filename_template",
            "retiros_asignados_15min__{yyyymm}__diagnostico.csv",
        )
    ).format(yyyymm=yyyymm)
    summary_filename = str(
        output_cfg.get(
            "assigned_15min_summary_filename_template",
            "retiros_asignados_15min__{yyyymm}__resumen.json",
        )
    ).format(yyyymm=yyyymm)
    manifest_filename = str(
        output_cfg.get(
            "assigned_15min_manifest_filename_template",
            "retiros_asignados_15min__{yyyymm}__manifest.json",
        )
    ).format(yyyymm=yyyymm)

    retiros_15min_path = (
        processed_dir / yyyymm / domain_subdir / retiros_stage_subdir / retiros_filename
    ).resolve()
    master_path = (inputs_master_dir / owners_master_subdir / owners_master_filename).resolve()
    factors_path = (
        processed_dir / yyyymm / domain_subdir / stage_subdir_asignacion / factors_filename
    ).resolve()

    output_dir = (
        processed_dir / yyyymm / domain_subdir / stage_subdir_retiros_asignados_15min
    ).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    output_z2_path = output_dir / z2_filename
    output_z3_path = output_dir / z3_filename
    diagnostic_path = output_dir / diagnostic_filename
    summary_path = output_dir / summary_filename
    manifest_path = output_dir / manifest_filename

    master_map = load_master(master_path, delimiter=delimiter)
    factors_map = load_factors(factors_path, delimiter=delimiter)

    result = construir_retiros_asignados_15min(
        retiros_15min_path=retiros_15min_path,
        master_map=master_map,
        factors_map=factors_map,
        output_z2_path=output_z2_path,
        output_z3_path=output_z3_path,
        delimiter=delimiter,
        encoding=encoding,
        diagnostic_path=diagnostic_path,
        summary_path=summary_path,
        manifest_path=manifest_path,
        config_path=config_path,
        calendar_config_path=calendar_config_path,
        calendar_config=calendar_config,
        master_path=master_path,
        factors_path=factors_path,
        period=yyyymm,
        factor_tolerance=project.contract.dvc.factor_tolerance,
        contract_id=project.contract.contract_id,
        contract_config_path=contract_config_path,
    )

    metrics = result["summary"]["metrics"]

    LOGGER.info("Retiros asignados 15min OK")
    LOGGER.info("Filas leídas 15min: %s", f"{metrics['total_rows_read_15min']:,}")
    LOGGER.info("Filas salida Z2: %s", f"{metrics['total_rows_output_z2']:,}")
    LOGGER.info("Filas salida Z3: %s", f"{metrics['total_rows_output_z3']:,}")
    LOGGER.info("Filas diagnóstico: %s", f"{metrics['diagnostic_rows']:,}")
    LOGGER.info("Modo Cuarto de Hora: %s", metrics["quarter_hour_mode"])
    LOGGER.info("Horas operacionales input: %s", metrics["operational_hours_input"])
    LOGGER.info("Intervalos operacionales input: %s", metrics["operational_intervals_input"])
    LOGGER.info("Horas operacionales Z2: %s", metrics["operational_hours_z2"])
    LOGGER.info("Intervalos operacionales Z2: %s", metrics["operational_intervals_z2"])
    LOGGER.info("Horas operacionales Z3: %s", metrics["operational_hours_z3"])
    LOGGER.info("Intervalos operacionales Z3: %s", metrics["operational_intervals_z3"])
    LOGGER.info("Salida Z2: %s", output_z2_path)
    LOGGER.info("Salida Z3: %s", output_z3_path)
    LOGGER.info("Resumen: %s", summary_path)
    LOGGER.info("Manifest: %s", manifest_path)


if __name__ == "__main__":
    main()
