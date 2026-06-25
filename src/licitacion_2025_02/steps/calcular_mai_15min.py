#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import base64
import csv
import json
import logging
import os
import re
import subprocess
import tempfile
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Set, Tuple

from openpyxl import load_workbook
from openpyxl.formula.translate import Translator
from openpyxl.workbook.properties import CalcProperties


LOGGER = logging.getLogger("mai_15min")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")

PMME_USD_MWH = 86.0720
PMME_LIMITS = {
    "0.3x": 25.8216,
    "0.5x": 43.0360,
    "1.0x": 86.0720,
    "1.5x": 129.1080,
    "1.7x": 146.3324,
}

METHODOLOGY_EXTENSION_ID = "calendario_operacional_v0_3_0"

OUTPUT_FIELDS = [
    "periodo",
    "yymm",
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
    "barra_oferta",
    "tension",
    "cmg_usd_mwh",
    "precio_contrato_usd_mwh",
    "pmme_usd_mwh",
    "limite_inferior_usd_mwh",
    "limite_superior_usd_mwh",
    "banda_ma",
    "mai_usd_mwh",
    "fuente_cmg",
    "metodologia",
]


@dataclass(frozen=True)
class Target:
    barra: str
    tension: int
    zona: str
    role: Optional[str] = None


@dataclass(frozen=True)
class TargetRun:
    target: Target
    input_path: Path
    sheet_name: str
    output_path: Path
    rows_loaded: int


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def find_project_root(start: Path) -> Path:
    start = start.resolve()
    for p in [start] + list(start.parents):
        if (p / "src").is_dir():
            return p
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
    p = Path(maybe_rel)
    return (root / p).resolve() if not p.is_absolute() else p.resolve()


def period_ids(period: str) -> tuple[str, str]:
    s = period.strip()

    m = PERIOD_RE.match(s)
    if m:
        yyyy = m.group("y")
        mm = m.group("m")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    m = YYYYMM_RE.match(s)
    if m:
        yyyy = m.group("y")
        mm = m.group("m")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    m = YYMM_RE.match(s)
    if m:
        yy = m.group("yy")
        mm = m.group("mm")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"20{yy}{mm}", f"{yy}{mm}"

    raise ValueError(
        f"Formato de periodo no reconocido: '{period}'. Usa 'YYYY-MM', 'YYYYMM' o 'YYMM'."
    )


def year_month_from_yyyymm(yyyymm: str) -> tuple[int, int]:
    if not YYYYMM_RE.match(yyyymm):
        raise ValueError(f"YYYYMM inválido: {yyyymm}")
    return int(yyyymm[:4]), int(yyyymm[4:6])


def normalize_key(value: Any) -> str:
    s = str(value).strip().lower()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^a-z0-9]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s


def normalize_barra(value: Any) -> str:
    return str(value).strip().upper()


def normalize_tension(value: Any) -> str:
    s = str(value).strip().replace(",", ".")
    if not s:
        return ""
    try:
        return str(int(float(s)))
    except ValueError:
        return str(value).strip()


def safe_filename(value: Any) -> str:
    s = str(value).strip()
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s)


def safe_sheet_name(name: str) -> str:
    name = re.sub(r"[:\\/?*\[\]]+", "_", name.strip())
    return name[:31] if len(name) > 31 else name


def parse_number(value: Any) -> Any:
    if value is None:
        return ""

    s = str(value).strip()
    if s == "":
        return ""

    s_num = s.replace(",", ".")

    if re.fullmatch(r"-?\d+", s_num):
        try:
            return int(s_num)
        except Exception:
            return s

    if re.fullmatch(r"-?\d+(\.\d+)?", s_num):
        try:
            return float(s_num)
        except Exception:
            return s

    return s


def parse_float(value: Any) -> Optional[float]:
    if value is None:
        return None

    if isinstance(value, (int, float)):
        return float(value)

    s = str(value).strip()
    if not s:
        return None

    s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def parse_optional_int(value: Any) -> Optional[int]:
    if value is None:
        return None

    text = str(value).strip().replace(",", ".")
    if not text:
        return None

    try:
        number = float(text)
    except ValueError:
        return None

    if not number.is_integer():
        return None

    return int(number)


def parse_required_int(value: Any, *, field_name: str) -> int:
    parsed = parse_optional_int(value)
    if parsed is None:
        raise ValueError(f"{field_name} inválido o vacío: {value!r}")
    return parsed


def read_csv_dicts(
    path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> tuple[List[str], List[Dict[str, str]]]:
    if not path.exists():
        raise FileNotFoundError(f"No existe CSV de entrada: {path}")

    enc = "utf-8-sig" if encoding.lower().replace("_", "-") == "utf-8" else encoding

    with path.open("r", encoding=enc, errors="replace", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado CSV: {path}")
        return list(reader.fieldnames), list(reader)


def write_csv(
    path: Path,
    fieldnames: List[str],
    rows: List[Dict[str, Any]],
    delimiter: str = ";",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=fieldnames,
            delimiter=delimiter,
            extrasaction="ignore",
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def row_lookup(row: Dict[str, Any]) -> Dict[str, str]:
    return {normalize_key(k): k for k in row.keys()}


def get_by_candidates(row: Dict[str, Any], candidates: List[str]) -> Any:
    lookup = row_lookup(row)

    for candidate in candidates:
        key = normalize_key(candidate)
        if key in lookup:
            return row.get(lookup[key])

    return ""


def find_value_containing(row: Dict[str, Any], fragments: List[str]) -> Any:
    lookup = row_lookup(row)
    norm_fragments = [normalize_key(f) for f in fragments]

    for norm_key, original_key in lookup.items():
        if all(fragment in norm_key for fragment in norm_fragments):
            value = row.get(original_key)
            if value not in (None, ""):
                return value

    return ""


def parse_date_value(value: Any) -> Optional[date]:
    if value is None:
        return None

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    s = str(value).strip()
    if not s:
        return None

    if "T" in s:
        s = s.replace("T", " ")

    date_part = s.split()[0]

    formats = [
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y%m%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%d%m%Y",
        "%d.%m.%Y",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(date_part, fmt).date()
        except ValueError:
            continue

    return None


def parse_datetime_value(value: Any) -> Optional[datetime]:
    if value is None:
        return None

    if isinstance(value, datetime):
        return value.replace(second=0, microsecond=0)

    s = str(value).strip()
    if not s:
        return None

    s = s.replace("Z", "").replace("T", " ")

    formats = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(s, fmt).replace(second=0, microsecond=0)
        except ValueError:
            continue

    try:
        return datetime.fromisoformat(s).replace(second=0, microsecond=0)
    except ValueError:
        return None


def extract_fecha_from_source(source_row: Dict[str, Any]) -> str:
    value = get_by_candidates(
        source_row,
        [
            "fecha",
            "Fecha",
            "Fecha_Medicion",
            "fecha_medicion",
            "fecha_medida",
            "dia",
        ],
    )
    return "" if value is None else str(value).strip()


def extract_hora_from_source(source_row: Dict[str, Any]) -> str:
    value = get_by_candidates(
        source_row,
        [
            "hora",
            "Hora",
            "HORA",
            "Hora_Medicion",
            "hora_medicion",
        ],
    )
    return "" if value is None else str(value).strip()


def extract_minuto_from_source(source_row: Dict[str, Any]) -> Optional[int]:
    value = get_by_candidates(
        source_row,
        [
            "minuto",
            "Minuto",
            "MINUTO",
        ],
    )

    if value not in (None, ""):
        parsed = parse_float(value)
        if parsed is not None:
            return int(parsed)

    fecha_raw = extract_fecha_from_source(source_row)
    dt = parse_datetime_value(fecha_raw)
    if dt is not None:
        return int(dt.minute)

    return None


def extract_cuarto_hora_from_source(source_row: Dict[str, Any], interval_index: int) -> int:
    value = get_by_candidates(
        source_row,
        [
            "Cuarto de Hora",
            "cuarto_hora",
            "Cuarto_Hora",
            "qh",
            "QH",
        ],
    )

    parsed = parse_float(value)
    if parsed is not None:
        qh = int(parsed)
        if qh in (1, 2, 3, 4):
            return qh

    minuto = extract_minuto_from_source(source_row)
    if minuto is not None:
        if minuto == 0:
            return 1
        if minuto == 15:
            return 2
        if minuto == 30:
            return 3
        if minuto == 45:
            return 4

    return ((interval_index - 1) % 4) + 1


def build_timestamp_reference(
    *,
    fecha_operacional: date,
    hora_operacional: int,
    cuarto_hora: int,
) -> tuple[str, str]:
    if hora_operacional > 24:
        return "", "SI"

    dt = datetime.combine(fecha_operacional, datetime.min.time()) + timedelta(
        hours=hora_operacional - 1,
        minutes=(cuarto_hora - 1) * 15,
    )
    return dt.isoformat(timespec="minutes"), "NO"


def build_operational_interval_metadata(
    source_row: Dict[str, Any],
    interval_index: int,
) -> Dict[str, Any]:
    fecha_raw = extract_fecha_from_source(source_row)
    hora_raw = extract_hora_from_source(source_row)
    minuto = extract_minuto_from_source(source_row)
    cuarto_hora = extract_cuarto_hora_from_source(source_row, interval_index)

    fecha_operacional = parse_date_value(fecha_raw)
    dt_from_fecha = parse_datetime_value(fecha_raw)

    if fecha_operacional is None and dt_from_fecha is not None:
        fecha_operacional = dt_from_fecha.date()

    if fecha_operacional is None:
        raise ValueError(
            f"No se pudo determinar fecha_operacional para intervalo {interval_index}: "
            f"fecha={fecha_raw!r}"
        )

    hora_float = parse_float(hora_raw)

    if hora_float is not None:
        hora_int = int(hora_float)

        if 1 <= hora_int <= 25:
            hora_operacional = hora_int
        elif 0 <= hora_int <= 23:
            hora_operacional = hora_int + 1
        else:
            raise ValueError(
                f"Hora operacional fuera de rango para intervalo {interval_index}: "
                f"hora={hora_raw!r}"
            )
    elif dt_from_fecha is not None:
        hora_operacional = int(dt_from_fecha.hour) + 1
    else:
        hora_operacional = ((interval_index - 1) // 4) % 24 + 1

    if cuarto_hora not in {1, 2, 3, 4}:
        if minuto in {0, 15, 30, 45}:
            cuarto_hora = int(minuto / 15) + 1
        else:
            raise ValueError(
                f"cuarto_hora fuera de rango para intervalo {interval_index}: {cuarto_hora}"
            )

    timestamp_ref, timestamp_ambigua = build_timestamp_reference(
        fecha_operacional=fecha_operacional,
        hora_operacional=hora_operacional,
        cuarto_hora=cuarto_hora,
    )

    fecha_compacta = fecha_operacional.strftime("%Y%m%d")
    intervalo_operacional = f"{fecha_compacta}_{hora_operacional:02d}_{cuarto_hora}"

    return {
        "fecha_original": fecha_raw,
        "hora_original": hora_raw,
        "cuarto_hora": cuarto_hora,
        "timestamp_intervalo": timestamp_ref,
        "fecha_operacional": fecha_operacional.isoformat(),
        "hora_operacional": hora_operacional,
        "hora_mes_operacional": "",
        "intervalo_operacional": intervalo_operacional,
        "timestamp_referencia": timestamp_ref,
        "timestamp_referencia_ambigua": timestamp_ambigua,
    }


def assign_hora_mes_operacional(rows: List[Dict[str, Any]]) -> None:
    hour_keys = sorted(
        {
            (
                str(row["fecha_operacional"]),
                int(row["hora_operacional"]),
            )
            for row in rows
        },
        key=lambda item: (item[0], item[1]),
    )

    hour_mapping = {key: idx for idx, key in enumerate(hour_keys, start=1)}

    for row in rows:
        key = (
            str(row["fecha_operacional"]),
            int(row["hora_operacional"]),
        )
        row["hora_mes_operacional"] = hour_mapping[key]


def load_calendar_config(repo_root: Path) -> tuple[Optional[Path], Dict[str, Any]]:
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
    if isinstance(profiles, Mapping) and isinstance(profiles.get(yyyymm), Mapping):
        return dict(profiles[yyyymm])

    calendar_model = calendar_cfg.get("calendar_model", {})
    if isinstance(calendar_model, Mapping):
        profiles = calendar_model.get("expected_month_profiles", {})
        if isinstance(profiles, Mapping) and isinstance(profiles.get(yyyymm), Mapping):
            return dict(profiles[yyyymm])

    return None


def calendar_metrics_from_rows(
    rows: Iterable[Mapping[str, Any]],
    *,
    scope_name: str,
    expected_profile: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    interval_by_key: Dict[str, Mapping[str, Any]] = {}

    for row in rows:
        key = str(row.get("intervalo_operacional", "")).strip()
        if key:
            interval_by_key[key] = row

    hours_by_day: Dict[str, Set[int]] = defaultdict(set)
    quarters_by_hour: Dict[Tuple[str, int], Set[int]] = defaultdict(set)

    for row in interval_by_key.values():
        day = str(row["fecha_operacional"])
        hour = int(row["hora_operacional"])
        quarter = int(row["cuarto_hora"])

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

        interval_count = 0
        day_missing = 0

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
        metrics["expected_operational_hours"] = expected_hours
        metrics["expected_15min_intervals"] = expected_intervals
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


def derive_template_value(
    *,
    header: str,
    source_row: Dict[str, Any],
    interval_index: int,
    target: Target,
) -> Any:
    if header in source_row:
        return parse_number(source_row.get(header, ""))

    lookup = row_lookup(source_row)
    norm_header = normalize_key(header)

    if norm_header in lookup:
        return parse_number(source_row.get(lookup[norm_header], ""))

    if norm_header in {"hora_correlativo", "correlativo", "intervalo_correlativo"}:
        return interval_index

    if norm_header in {"nombre_barra", "barra", "barra_oferta"}:
        return target.barra

    if norm_header in {"tension", "kv"}:
        return target.tension

    if "fecha" in norm_header:
        value = get_by_candidates(
            source_row,
            [
                "fecha",
                "Fecha",
                "Fecha_Medicion",
                "fecha_medicion",
                "fecha_medida",
                "dia",
            ],
        )
        return parse_number(value)

    if norm_header in {"hora", "hora_medicion", "hora_medida"}:
        value = get_by_candidates(
            source_row,
            [
                "hora",
                "Hora",
                "HORA",
                "Hora_Medicion",
                "hora_medicion",
            ],
        )
        return parse_number(value)

    if "minuto" in norm_header:
        value = get_by_candidates(
            source_row,
            [
                "minuto",
                "Minuto",
                "MINUTO",
            ],
        )
        return parse_number(value)

    if "cuarto" in norm_header:
        value = get_by_candidates(
            source_row,
            [
                "Cuarto de Hora",
                "cuarto_hora",
                "Cuarto_Hora",
                "qh",
                "QH",
            ],
        )
        if value not in (None, ""):
            return parse_number(value)
        return ((interval_index - 1) % 4) + 1

    if "cmg" in norm_header or "costo_marginal" in norm_header:
        value = find_value_containing(source_row, ["cmg"])
        if value in (None, ""):
            value = find_value_containing(source_row, ["costo", "marginal"])
        return parse_number(value)

    return ""


def fill_values_from_csv_15min(
    ws,
    csv_rows: List[Dict[str, str]],
    template_headers: List[str],
    target: Target,
) -> int:
    for interval_index, row in enumerate(csv_rows, start=1):
        excel_row = interval_index + 1

        for col_idx, header in enumerate(template_headers, start=1):
            value = derive_template_value(
                header=header,
                source_row=row,
                interval_index=interval_index,
                target=target,
            )
            ws.cell(row=excel_row, column=col_idx, value=value)

    return len(csv_rows)


def clear_data_area(ws, start_row: int = 2, end_col: int = 9) -> None:
    max_row = ws.max_row
    for row_idx in range(start_row, max_row + 1):
        for col_idx in range(1, end_col + 1):
            ws.cell(row=row_idx, column=col_idx).value = None


def fill_down_formulas(ws, start_row: int, end_row: int, col_letter: str) -> None:
    if end_row < start_row:
        return

    src_cell = f"{col_letter}{start_row}"
    src_formula = ws[src_cell].value

    if not src_formula or not isinstance(src_formula, str) or not src_formula.startswith("="):
        raise ValueError(f"No hay fórmula en {ws.title}!{src_cell} para rellenar hacia abajo.")

    for row_idx in range(start_row + 1, end_row + 1):
        target_cell = f"{col_letter}{row_idx}"
        ws[target_cell].value = Translator(src_formula, origin=src_cell).translate_formula(target_cell)


def configure_workbook_recalc_on_open(wb) -> None:
    wb.calculation = CalcProperties(
        calcMode="auto",
        fullCalcOnLoad=True,
        forceFullCalc=True,
    )


def recalc_workbook_with_excel(workbook_path: Path, timeout_seconds: int = 300) -> None:
    if os.name != "nt":
        raise RuntimeError("La automatización de Excel para recálculo solo está soportada en Windows.")

    workbook_ps = str(workbook_path).replace("'", "''")

    powershell_script = f"""
$ErrorActionPreference = 'Stop'
$WorkbookPath = '{workbook_ps}'

$excel = $null
$workbook = $null

try {{
    $excel = New-Object -ComObject Excel.Application
    $excel.Visible = $false
    $excel.DisplayAlerts = $false
    $excel.EnableEvents = $false
    $excel.AskToUpdateLinks = $false

    if (-not (Test-Path -LiteralPath $WorkbookPath)) {{
        throw "No existe el workbook: $WorkbookPath"
    }}

    $workbook = $excel.Workbooks.Open($WorkbookPath, 0, $false)

    $workbook.ForceFullCalculation = $true
    $workbook.RefreshAll()
    $excel.CalculateFullRebuild()

    try {{
        $excel.CalculateUntilAsyncQueriesDone()
    }} catch {{
    }}

    Start-Sleep -Milliseconds 1000

    $workbook.Save()
    $workbook.Close($true)
}}
finally {{
    if ($workbook -ne $null) {{
        try {{ $workbook.Close($false) }} catch {{ }}
    }}
    if ($excel -ne $null) {{
        try {{ $excel.Quit() }} catch {{ }}
    }}

    [System.GC]::Collect()
    [System.GC]::WaitForPendingFinalizers()
    [System.GC]::Collect()
    [System.GC]::WaitForPendingFinalizers()
}}
"""

    encoded_command = base64.b64encode(
        powershell_script.encode("utf-16le")
    ).decode("ascii")

    result = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-EncodedCommand",
            encoded_command,
        ],
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
    )

    if result.returncode != 0:
        raise RuntimeError(
            "Falló el recálculo automático con Excel.\n"
            f"STDOUT:\n{result.stdout}\n"
            f"STDERR:\n{result.stderr}"
        )


def create_sheet_from_base(wb, base_sheet_name: str, new_sheet_name: str):
    if base_sheet_name not in wb.sheetnames:
        raise ValueError(
            f"No existe hoja base '{base_sheet_name}' en la plantilla. "
            f"Hojas disponibles: {wb.sheetnames}"
        )

    final_name = safe_sheet_name(new_sheet_name)

    if final_name in wb.sheetnames:
        del wb[final_name]

    ws = wb.copy_worksheet(wb[base_sheet_name])
    ws.title = final_name
    return ws


def get_template_headers(ws) -> List[str]:
    headers: List[str] = []

    for col_idx in range(1, 10):
        value = ws.cell(row=1, column=col_idx).value
        if value is None or str(value).strip() == "":
            raise ValueError(
                f"Falta encabezado en hoja '{ws.title}', columna {col_idx}. "
                "La hoja base debe tener encabezados en A:I."
            )
        headers.append(str(value).strip())

    return headers


def infer_zone(target: Dict[str, Any]) -> str:
    if target.get("zona") is not None and str(target.get("zona")).strip():
        return str(target["zona"]).strip().lower()

    barra = normalize_barra(target.get("barra", ""))

    if barra == "A.JAHUEL":
        return "z2"
    if barra == "CHARRUA":
        return "z3"

    raise ValueError(f"No se pudo inferir zona para target: {target}")


def load_targets(config: Dict[str, Any]) -> List[Target]:
    targets_cfg = config.get("targets") or []
    if not isinstance(targets_cfg, list) or not targets_cfg:
        raise ValueError("No se encontraron targets en config/cmg_extract.json")

    targets: List[Target] = []

    for item in targets_cfg:
        if not isinstance(item, dict):
            raise ValueError(f"Target inválido: {item}")

        if "barra" not in item or "tension" not in item:
            raise ValueError(f"Target incompleto: {item}")

        barra = str(item["barra"]).strip()
        tension = int(float(str(item["tension"]).replace(",", ".")))
        zona = infer_zone(item)
        role = str(item.get("role")).strip() if item.get("role") is not None else None

        targets.append(Target(barra=barra, tension=tension, zona=zona, role=role))

    return targets


def classify_pmme_band(cmg: Optional[float], pmme: float = PMME_USD_MWH) -> str:
    if cmg is None:
        return "sin_cmg"

    if pmme == 0:
        return "pmme_cero"

    ratio = cmg / pmme

    if ratio < 0.3:
        return "menor_0_3_pmme"
    if ratio < 0.5:
        return "entre_0_3_y_0_5_pmme"
    if ratio < 1.0:
        return "entre_0_5_y_1_0_pmme"
    if ratio < 1.5:
        return "entre_1_0_y_1_5_pmme"
    if ratio < 1.7:
        return "entre_1_5_y_1_7_pmme"
    return "mayor_igual_1_7_pmme"


def set_month_in_template(wb, yyyymm: str) -> None:
    if "Mecanismo_Ajuste_Precios" not in wb.sheetnames:
        raise ValueError("La plantilla no contiene la hoja 'Mecanismo_Ajuste_Precios'.")

    year, month = year_month_from_yyyymm(yyyymm)
    ws = wb["Mecanismo_Ajuste_Precios"]
    ws["M2"].value = date(year, month, 1)
    ws["M2"].number_format = "mmmm yyyy"


def input_path_for_target(
    *,
    processed_dir: Path,
    yyyymm: str,
    yymm: str,
    target: Target,
    cmg_config: Dict[str, Any],
) -> Path:
    output_cfg = cmg_config.get("output") or {}

    domain_subdir = str(output_cfg.get("domain_subdir", "ma")).strip()
    stage_subdir_15min = str(output_cfg.get("stage_subdir_15min", "15min")).strip()
    template_15min = str(output_cfg.get("template_15min", "{base}__{barra}__{tension}.csv"))

    base = f"cmg{yymm}_15min"

    filename = template_15min.format(
        base=base,
        barra=safe_filename(target.barra),
        tension=safe_filename(str(target.tension)),
        yyyymm=yyyymm,
        yymm=yymm,
    )

    return (processed_dir / yyyymm / domain_subdir / stage_subdir_15min / filename).resolve()


def output_path_for_target(
    *,
    processed_dir: Path,
    yyyymm: str,
    target: Target,
    cmg_config: Dict[str, Any],
) -> Path:
    output_cfg = cmg_config.get("output") or {}

    domain_subdir = str(output_cfg.get("domain_subdir", "ma")).strip()
    stage_subdir_mai_15min = str(output_cfg.get("stage_subdir_mai_15min", "mai_15min")).strip()

    zona = target.zona.lower()

    if zona == "z2":
        filename_template = str(
            output_cfg.get("template_mai_15min_z2", "mai_15min__z2__{yyyymm}.csv")
        )
    elif zona == "z3":
        filename_template = str(
            output_cfg.get("template_mai_15min_z3", "mai_15min__z3__{yyyymm}.csv")
        )
    else:
        filename_template = f"mai_15min__{zona}__{{yyyymm}}.csv"

    filename = filename_template.format(yyyymm=yyyymm)

    return (processed_dir / yyyymm / domain_subdir / stage_subdir_mai_15min / filename).resolve()


def extract_mai_rows_from_recalculated_sheet(
    *,
    workbook_path: Path,
    sheet_name: str,
    source_rows: List[Dict[str, str]],
    target: Target,
    yyyymm: str,
    yymm: str,
    input_path: Path,
    methodology_id: str,
) -> List[Dict[str, Any]]:
    wb = load_workbook(workbook_path, data_only=True)

    if sheet_name not in wb.sheetnames:
        raise ValueError(
            f"No existe hoja '{sheet_name}' en workbook recalculado. "
            f"Hojas disponibles: {wb.sheetnames}"
        )

    ws = wb[sheet_name]
    out: List[Dict[str, Any]] = []

    for interval_index, source_row in enumerate(source_rows, start=1):
        excel_row = interval_index + 1

        cmg = parse_float(ws.cell(row=excel_row, column=7).value)   # G
        pci = parse_float(ws.cell(row=excel_row, column=10).value)  # J
        mai = parse_float(ws.cell(row=excel_row, column=11).value)  # K

        if mai is None:
            raise ValueError(
                f"La hoja '{sheet_name}' sigue sin valor calculado en K{excel_row} "
                "después del recálculo automático."
            )

        interval_meta = build_operational_interval_metadata(source_row, interval_index)

        out.append(
            {
                "periodo": yyyymm,
                "yymm": yymm,
                "fecha": interval_meta["fecha_original"],
                "hora": interval_meta["hora_original"],
                "cuarto_hora": interval_meta["cuarto_hora"],
                "timestamp_intervalo": interval_meta["timestamp_intervalo"],
                "fecha_operacional": interval_meta["fecha_operacional"],
                "hora_operacional": interval_meta["hora_operacional"],
                "hora_mes_operacional": interval_meta["hora_mes_operacional"],
                "intervalo_operacional": interval_meta["intervalo_operacional"],
                "timestamp_referencia": interval_meta["timestamp_referencia"],
                "timestamp_referencia_ambigua": interval_meta["timestamp_referencia_ambigua"],
                "zona": target.zona.lower(),
                "barra_oferta": target.barra,
                "tension": int(target.tension),
                "cmg_usd_mwh": "" if cmg is None else cmg,
                "precio_contrato_usd_mwh": "" if pci is None else pci,
                "pmme_usd_mwh": PMME_USD_MWH,
                "limite_inferior_usd_mwh": PMME_LIMITS["0.3x"],
                "limite_superior_usd_mwh": PMME_LIMITS["1.7x"],
                "banda_ma": classify_pmme_band(cmg),
                "mai_usd_mwh": mai,
                "fuente_cmg": str(input_path),
                "metodologia": methodology_id,
            }
        )

    assign_hora_mes_operacional(out)
    return out


def numeric_values(rows: List[Dict[str, Any]], field: str) -> List[float]:
    out: List[float] = []
    for row in rows:
        value = parse_float(row.get(field))
        if value is not None:
            out.append(value)
    return out


def summarize_rows(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    cmg_values = numeric_values(rows, "cmg_usd_mwh")
    mai_values = numeric_values(rows, "mai_usd_mwh")
    band_counter = Counter(str(row.get("banda_ma", "")) for row in rows)

    return {
        "rows": len(rows),
        "cmg_min": min(cmg_values) if cmg_values else None,
        "cmg_max": max(cmg_values) if cmg_values else None,
        "cmg_promedio_simple": sum(cmg_values) / len(cmg_values) if cmg_values else None,
        "mai_min": min(mai_values) if mai_values else None,
        "mai_max": max(mai_values) if mai_values else None,
        "mai_promedio_simple": sum(mai_values) / len(mai_values) if mai_values else None,
        "intervalos_con_mai_distinto_de_cero": sum(1 for value in mai_values if abs(value) > 1e-12),
        "conteo_por_banda": dict(sorted(band_counter.items())),
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Calcula MAi con granularidad quinceminutal usando la misma fórmula "
            "de la plantilla Excel del MA."
        )
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--periodo", type=str, help="Periodo 'YYYY-MM' o 'YYYYMM' (ej: 2026-02).")
    group.add_argument("--yymm", type=str, help="YYMM directo (ej: 2602).")

    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Ruta a config/cmg_extract.json. Default: <repo>/config/cmg_extract.json",
    )
    parser.add_argument(
        "--methodology-config",
        type=str,
        default=None,
        help="Ruta a config/calculation_methodology.json. Default: <repo>/config/calculation_methodology.json",
    )
    parser.add_argument(
        "--template",
        type=str,
        default=None,
        help="Ruta a plantilla MA. Default: paths.template_ma_path del config.",
    )
    parser.add_argument(
        "--base-sheet",
        type=str,
        default="cmgYYMM_1h__BARRA",
        help="Hoja base de la plantilla que contiene fórmulas J/K.",
    )
    parser.add_argument("--delimiter", type=str, default=None, help="Override delimitador CSV.")
    parser.add_argument("--encoding", type=str, default=None, help="Override encoding CSV.")
    parser.add_argument("--keep-temp-workbook", action="store_true", help="Conserva workbook temporal de cálculo.")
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

    script_path = Path(__file__).resolve()
    repo_root = find_project_root(script_path.parent)

    cmg_config_path = (
        Path(args.config).resolve()
        if args.config
        else (repo_root / "config" / "cmg_extract.json").resolve()
    )
    methodology_config_path = (
        Path(args.methodology_config).resolve()
        if args.methodology_config
        else (repo_root / "config" / "calculation_methodology.json").resolve()
    )
    calendar_config_path, calendar_config = load_calendar_config(repo_root)
    expected_profile = expected_profile_for_period(calendar_config, yyyymm) if calendar_config else None

    cmg_config = load_json(cmg_config_path)
    methodology_config = load_json(methodology_config_path)

    methodology_id = (
        methodology_config.get("methodology", {}).get("methodology_id")
        or "ma_dvc_15min_valoriza_luego_agrega"
    )

    paths_cfg = cmg_config.get("paths") or {}
    processed_dir = resolve_path(repo_root, str(paths_cfg.get("processed_dir", "data/processed")))

    template_cfg = args.template or str(
        paths_cfg.get("template_ma_path", "templates/ma/MA_Licitacion2025_02_template.xlsx")
    )
    template_path = resolve_path(repo_root, template_cfg)

    if not template_path.exists():
        raise FileNotFoundError(f"No existe plantilla MA: {template_path}")

    input_cfg = cmg_config.get("input") or {}
    delimiter = args.delimiter if args.delimiter is not None else str(input_cfg.get("delimiter", ";"))
    encoding = args.encoding if args.encoding is not None else str(input_cfg.get("encoding", "utf-8"))

    targets = load_targets(cmg_config)

    LOGGER.info("Periodo: %s", yyyymm)
    LOGGER.info("Config CMg: %s", cmg_config_path)
    LOGGER.info("Config metodología: %s", methodology_config_path)
    LOGGER.info("Config calendario operacional: %s", calendar_config_path)
    LOGGER.info("Plantilla MA: %s", template_path)
    LOGGER.info("Metodología: %s", methodology_id)

    runs: List[TargetRun] = []
    source_rows_by_sheet: Dict[str, List[Dict[str, str]]] = {}

    temp_dir_obj = tempfile.TemporaryDirectory(prefix=f"mai_15min_{yyyymm}_")
    temp_dir = Path(temp_dir_obj.name)

    try:
        temp_workbook = (temp_dir / f"MAi_15min_calc__{yyyymm}.xlsx").resolve()

        wb = load_workbook(template_path)
        configure_workbook_recalc_on_open(wb)
        set_month_in_template(wb, yyyymm)

        for target in targets:
            input_path = input_path_for_target(
                processed_dir=processed_dir,
                yyyymm=yyyymm,
                yymm=yymm,
                target=target,
                cmg_config=cmg_config,
            )
            output_path = output_path_for_target(
                processed_dir=processed_dir,
                yyyymm=yyyymm,
                target=target,
                cmg_config=cmg_config,
            )

            _csv_headers, csv_rows = read_csv_dicts(
                input_path,
                delimiter=delimiter,
                encoding=encoding,
            )

            if not csv_rows:
                raise ValueError(f"CSV CMg 15min sin filas: {input_path}")

            sheet_name = safe_sheet_name(f"mai15_{target.zona}_{safe_filename(target.barra)}")
            ws = create_sheet_from_base(wb, args.base_sheet, sheet_name)

            template_headers = get_template_headers(ws)
            clear_data_area(ws, start_row=2, end_col=9)

            rows_loaded = fill_values_from_csv_15min(
                ws=ws,
                csv_rows=csv_rows,
                template_headers=template_headers,
                target=target,
            )

            last_row = rows_loaded + 1
            fill_down_formulas(ws, start_row=2, end_row=last_row, col_letter="J")
            fill_down_formulas(ws, start_row=2, end_row=last_row, col_letter="K")
            ws.freeze_panes = "A2"

            runs.append(
                TargetRun(
                    target=target,
                    input_path=input_path,
                    sheet_name=sheet_name,
                    output_path=output_path,
                    rows_loaded=rows_loaded,
                )
            )
            source_rows_by_sheet[sheet_name] = csv_rows

            LOGGER.info(
                "Preparado cálculo 15min | zona=%s | barra=%s | filas=%s | input=%s",
                target.zona,
                target.barra,
                f"{rows_loaded:,}",
                input_path,
            )

        wb.save(temp_workbook)

        LOGGER.info("Workbook temporal generado: %s", temp_workbook)
        LOGGER.info("Iniciando recálculo automático con Excel...")
        recalc_workbook_with_excel(temp_workbook)
        LOGGER.info("Recálculo automático OK.")

        summary_by_zone: Dict[str, Any] = {}
        outputs: Dict[str, str] = {}
        calendar_metrics_by_zone: Dict[str, Any] = {}

        for run in runs:
            rows = extract_mai_rows_from_recalculated_sheet(
                workbook_path=temp_workbook,
                sheet_name=run.sheet_name,
                source_rows=source_rows_by_sheet[run.sheet_name],
                target=run.target,
                yyyymm=yyyymm,
                yymm=yymm,
                input_path=run.input_path,
                methodology_id=methodology_id,
            )

            calendar_metrics = calendar_metrics_from_rows(
                rows,
                scope_name=f"mai_15min_{run.target.zona.lower()}",
                expected_profile=expected_profile,
            )
            raise_if_critical(calendar_metrics["validation_issues"])

            write_csv(run.output_path, OUTPUT_FIELDS, rows, delimiter=delimiter)

            zone_key = run.target.zona.lower()
            summary_by_zone[zone_key] = {
                "zona": zone_key,
                "barra_oferta": run.target.barra,
                "tension": int(run.target.tension),
                "input_path": str(run.input_path),
                "output_path": str(run.output_path),
                **summarize_rows(rows),
                "operational_calendar": calendar_metrics,
            }
            calendar_metrics_by_zone[zone_key] = calendar_metrics
            outputs[f"mai_15min_{zone_key}"] = str(run.output_path)

            LOGGER.info(
                "CSV MAi 15min OK | zona=%s | filas=%s | horas=%s | intervalos=%s | %s",
                zone_key,
                f"{len(rows):,}",
                calendar_metrics["unique_operational_hours"],
                calendar_metrics["unique_operational_15min_intervals"],
                run.output_path,
            )

        output_cfg = cmg_config.get("output") or {}
        domain_subdir = str(output_cfg.get("domain_subdir", "ma")).strip()
        stage_subdir_mai_15min = str(output_cfg.get("stage_subdir_mai_15min", "mai_15min")).strip()
        out_dir = (processed_dir / yyyymm / domain_subdir / stage_subdir_mai_15min).resolve()
        out_dir.mkdir(parents=True, exist_ok=True)

        summary_name = str(
            output_cfg.get("template_mai_15min_summary", "mai_15min__{yyyymm}__resumen.json")
        ).format(yyyymm=yyyymm)
        manifest_name = str(
            output_cfg.get("template_mai_15min_manifest", "mai_15min__{yyyymm}__manifest.json")
        ).format(yyyymm=yyyymm)

        summary_path = (out_dir / summary_name).resolve()
        manifest_path = (out_dir / manifest_name).resolve()

        summary = {
            "created_at_utc": _utc_now_iso(),
            "yyyymm": yyyymm,
            "yymm": yymm,
            "methodology_id": methodology_id,
            "methodology_extension_id": METHODOLOGY_EXTENSION_ID,
            "source_granularity": "15min",
            "output_granularity": "15min",
            "calendar_model": "operational_calendar",
            "primary_interval_key": "intervalo_operacional",
            "timestamp_policy": {
                "timestamp_intervalo": "auxiliary_only",
                "timestamp_is_primary_key": False,
            },
            "pmme_usd_mwh": PMME_USD_MWH,
            "pmme_limits": PMME_LIMITS,
            "operational_calendar": {
                "calendar_config": str(calendar_config_path) if calendar_config_path else None,
                "expected_month_profile": expected_profile,
                "zones": calendar_metrics_by_zone,
            },
            "zones": summary_by_zone,
        }

        manifest = {
            "created_at_utc": _utc_now_iso(),
            "script": str(Path(__file__).resolve()),
            "yyyymm": yyyymm,
            "yymm": yymm,
            "methodology": {
                "methodology_id": methodology_id,
                "methodology_extension_id": METHODOLOGY_EXTENSION_ID,
                "source_granularity": "15min",
                "output_granularity": "15min",
                "calendar_model": "operational_calendar",
                "primary_interval_key": "intervalo_operacional",
                "timestamp_policy": {
                    "timestamp_intervalo": "auxiliary_only",
                    "timestamp_is_primary_key": False,
                    "rule": "No se usa timestamp calendario como clave primaria de cruce o agregación.",
                },
                "calculation_engine": "Plantilla Excel MA, columnas J/K recalculadas con Microsoft Excel COM",
            },
            "configs": {
                "cmg_extract": str(cmg_config_path),
                "calculation_methodology": str(methodology_config_path),
                "calendario_operacional": str(calendar_config_path) if calendar_config_path else None,
            },
            "template": {
                "path": str(template_path),
                "base_sheet": args.base_sheet,
            },
            "inputs": {
                f"{run.target.zona.lower()}": str(run.input_path)
                for run in runs
            },
            "outputs": {
                **outputs,
                "summary": str(summary_path),
                "manifest": str(manifest_path),
            },
            "schema": {
                "output_fields": OUTPUT_FIELDS,
            },
            "parameters": {
                "pmme_usd_mwh": PMME_USD_MWH,
                "pmme_limits": PMME_LIMITS,
                "delimiter": delimiter,
                "encoding": encoding,
            },
            "operational_calendar": {
                "expected_month_profile": expected_profile,
                "zones": calendar_metrics_by_zone,
            },
            "runs": [
                {
                    "zona": run.target.zona.lower(),
                    "barra_oferta": run.target.barra,
                    "tension": int(run.target.tension),
                    "input_path": str(run.input_path),
                    "sheet_name": run.sheet_name,
                    "output_path": str(run.output_path),
                    "rows_loaded": run.rows_loaded,
                    "operational_calendar": calendar_metrics_by_zone.get(run.target.zona.lower()),
                }
                for run in runs
            ],
            "temporary_workbook": str(temp_workbook) if args.keep_temp_workbook else None,
        }

        summary_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        LOGGER.info("Resumen OK | %s", summary_path)
        LOGGER.info("Manifest OK | %s", manifest_path)

        if args.keep_temp_workbook:
            keep_path = (out_dir / f"MAi_15min_calc__{yyyymm}.xlsx").resolve()
            temp_workbook.replace(keep_path)
            LOGGER.info("Workbook temporal conservado en: %s", keep_path)

    finally:
        if not args.keep_temp_workbook:
            temp_dir_obj.cleanup()


if __name__ == "__main__":
    main()