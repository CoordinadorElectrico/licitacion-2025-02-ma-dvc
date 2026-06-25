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
from openpyxl.workbook.properties import CalcProperties


LOGGER = logging.getLogger("dvc_excel_15min")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")

EPS = 1e-9

METHODOLOGY_ID = "15min_valoriza_luego_agrega"
METHODOLOGY_EXTENSION_ID = "calendario_operacional_v0_3_0"

SIGN_CONVENTION = {
    "energy_source_unit": "kWh",
    "energy_source_sign": "Se mantiene el signo original proveniente del balance.",
    "conversion_to_mwh_for_dvc": "energia_eq_mwh = energia_pto_compra_kwh * (fm_k / fm_po_zona) / -1000",
    "reason": (
        "La convención histórica del flujo DVC usa retiros valorizables positivos "
        "mediante división por -1000. Esta conversión queda centralizada en este script "
        "y no escondida en fórmulas Excel."
    ),
}

OPERATIONAL_FIELDS = [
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
]

DVC_15MIN_FIELDS = [
    *OPERATIONAL_FIELDS,
    "zona",
    "barra_pto_compra",
    "Barra_Pto_Compra",
    "energia_pto_compra_kwh",
    "fm",
    "fm_po",
    "factor_modulacion",
    "energia_eq_mwh",
    "mai_usd_mwh",
    "dvc_usd",
    "source_rows_count",
    "metodologia_calculo",
    "sign_convention",
]

DVC_HOURLY_FIELDS = [
    "fecha_hora",
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "hora",
    "timestamp_referencia_hora",
    "timestamp_referencia_ambigua",
    "energia_eq_z2_mwh",
    "energia_eq_z3_mwh",
    "energia_eq_total_mwh",
    "dvc_z2_usd",
    "dvc_z3_usd",
    "dvc_total_usd",
    "mai_eq_z2_usd_mwh",
    "mai_eq_z3_usd_mwh",
    "metodologia_calculo",
]

MAEQ_FIELDS = [
    "fecha_hora",
    "fecha_operacional",
    "hora_operacional",
    "hora_mes_operacional",
    "hora",
    "energia_eq_z2_mwh",
    "energia_eq_z3_mwh",
    "dvc_z2_usd",
    "dvc_z3_usd",
    "mai_eq_z2_usd_mwh",
    "mai_eq_z3_usd_mwh",
    "zero_energy_z2",
    "zero_energy_z3",
]

ENERGY_SHEET_FIELDS = [
    *OPERATIONAL_FIELDS,
    "zona",
    "barra_pto_compra",
    "energia_pto_compra_kwh",
    "source_rows_count",
    "sign_convention",
]

MAI_SHEET_FIELDS = [
    *OPERATIONAL_FIELDS,
    "zona",
    "barra_oferta",
    "tension",
    "cmg_usd_mwh",
    "precio_contrato_usd_mwh",
    "mai_usd_mwh",
    "banda_ma",
    "metodologia",
]

MODULATION_FIELDS = [
    "Barra_Pto_Compra",
    "fm",
    "normalizada",
    "uso",
]

VALIDATION_FIELDS = [
    "categoria",
    "validacion",
    "resultado",
    "detalle",
]

CALENDAR_VALIDATION_FIELDS = [
    "scope_name",
    "calendar_model",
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


def format_template(template: str, *, yyyymm: str, yymm: str) -> str:
    return template.format(yyyymm=yyyymm, yymm=yymm)


def normalize_header(value: Any) -> str:
    text = str(value).replace("\ufeff", "").strip()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text


def normalize_text(value: Any) -> str:
    text = str(value).strip()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.upper()
    text = re.sub(r"\s+", " ", text).strip()
    return text


def csv_encoding(encoding: str) -> str:
    normalized = encoding.lower().replace("_", "-")
    return "utf-8-sig" if normalized == "utf-8" else encoding


def parse_float(value: Any) -> float:
    if value is None:
        return 0.0

    if isinstance(value, (int, float)):
        return float(value)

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


def parse_date_value(value: Any) -> date:
    text = str(value).strip()

    if not text:
        raise ValueError("Fecha vacía.")

    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y%m%d", "%d-%m-%Y", "%d/%m/%Y", "%d%m%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue

    try:
        return datetime.fromisoformat(text.replace("Z", "")).date()
    except ValueError as exc:
        raise ValueError(f"No se pudo parsear fecha operacional: {value!r}") from exc


def timestamp_reference(
    fecha_operacional: str,
    hora_operacional: int,
    cuarto_hora: int,
) -> Tuple[str, str]:
    if hora_operacional > 24:
        return "", "SI"

    op_date = parse_date_value(fecha_operacional)
    dt = datetime(op_date.year, op_date.month, op_date.day) + timedelta(
        hours=hora_operacional - 1,
        minutes=(cuarto_hora - 1) * 15,
    )

    return dt.isoformat(timespec="minutes"), "NO"


def infer_interval_from_operational_row(
    row: Mapping[str, Any],
    *,
    source_name: str,
    default_zona: str,
    treat_hora_as_operational: bool,
) -> Dict[str, Any]:
    fecha_operacional_raw = get_first(row, ["fecha_operacional"], "")
    fecha_raw = get_first(row, ["fecha"], "")

    if fecha_operacional_raw:
        fecha_operacional = parse_date_value(fecha_operacional_raw).isoformat()
    elif fecha_raw:
        fecha_operacional = parse_date_value(fecha_raw).isoformat()
    else:
        raise ValueError(f"Fila sin fecha/fecha_operacional en {source_name}")

    hora_operacional_raw = get_first(row, ["hora_operacional"], "")
    if hora_operacional_raw != "":
        hora_operacional = parse_required_int(hora_operacional_raw, field_name="hora_operacional")
    elif treat_hora_as_operational:
        hora_operacional = parse_required_int(get_first(row, ["hora"], ""), field_name="hora")
    else:
        raise ValueError(
            f"Fila sin hora_operacional en {source_name}. "
            "Para energía se exige campo operacional explícito."
        )

    cuarto_hora = parse_required_int(
        get_first(row, ["cuarto_hora", "Cuarto de Hora", "qh"], ""),
        field_name="cuarto_hora",
    )

    if not (1 <= hora_operacional <= 25):
        raise ValueError(f"hora_operacional fuera de rango en {source_name}: {hora_operacional}")

    if cuarto_hora not in {1, 2, 3, 4}:
        raise ValueError(f"cuarto_hora fuera de rango en {source_name}: {cuarto_hora}")

    fecha_compacta = fecha_operacional.replace("-", "")

    intervalo_operacional = str(get_first(row, ["intervalo_operacional"], "")).strip()
    if not intervalo_operacional:
        intervalo_operacional = f"{fecha_compacta}_{hora_operacional:02d}_{cuarto_hora}"

    timestamp_ref = str(
        get_first(
            row,
            ["timestamp_referencia", "timestamp_intervalo", "timestamp", "datetime"],
            "",
        )
    ).strip()
    timestamp_ambigua = normalize_bool_si(get_first(row, ["timestamp_referencia_ambigua"], ""))

    if not timestamp_ref:
        timestamp_ref, timestamp_ambigua = timestamp_reference(
            fecha_operacional,
            hora_operacional,
            cuarto_hora,
        )

    hora_mes_operacional = parse_optional_int(get_first(row, ["hora_mes_operacional"], ""))

    legacy_hora = get_first(row, ["hora"], "")
    if legacy_hora == "":
        legacy_hora = hora_mes_operacional if hora_mes_operacional is not None else ""

    return {
        "fecha": fecha_compacta,
        "hora": legacy_hora,
        "cuarto_hora": cuarto_hora,
        "timestamp_intervalo": str(get_first(row, ["timestamp_intervalo"], timestamp_ref)).strip(),
        "fecha_operacional": fecha_operacional,
        "hora_operacional": hora_operacional,
        "hora_mes_operacional": hora_mes_operacional if hora_mes_operacional is not None else "",
        "intervalo_operacional": intervalo_operacional,
        "timestamp_referencia": timestamp_ref,
        "timestamp_referencia_ambigua": timestamp_ambigua,
        "zona": str(get_first(row, ["zona"], default_zona)).strip().upper() or default_zona,
    }


def hour_key(meta: Mapping[str, Any]) -> Tuple[str, int]:
    return str(meta["fecha_operacional"]), int(meta["hora_operacional"])


def interval_sort_key(meta: Mapping[str, Any]) -> Tuple[str, int, int, str]:
    return (
        str(meta["fecha_operacional"]),
        int(meta["hora_operacional"]),
        int(meta["cuarto_hora"]),
        str(meta["intervalo_operacional"]),
    )


def assign_hora_mes_to_rows(rows: List[Dict[str, Any]]) -> Dict[Tuple[str, int], int]:
    hour_keys = sorted(
        {
            (
                str(row["fecha_operacional"]),
                int(row["hora_operacional"]),
            )
            for row in rows
        },
        key=lambda key: (key[0], key[1]),
    )
    mapping = {key: idx for idx, key in enumerate(hour_keys, start=1)}

    for row in rows:
        hm = mapping[(str(row["fecha_operacional"]), int(row["hora_operacional"]))]
        row["hora_mes_operacional"] = hm
        row["hora"] = hm

    return mapping


def assign_hora_mes_to_aux_rows(
    rows: List[Dict[str, Any]],
    hour_mapping: Mapping[Tuple[str, int], int],
) -> None:
    for row in rows:
        key = (str(row["fecha_operacional"]), int(row["hora_operacional"]))
        if key in hour_mapping:
            hm = hour_mapping[key]
            row["hora_mes_operacional"] = hm
            row["hora"] = hm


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
    if isinstance(profiles, Mapping) and isinstance(profiles.get(yyyymm), Mapping):
        return dict(profiles[yyyymm])

    calendar_model = calendar_cfg.get("calendar_model", {})
    if isinstance(calendar_model, Mapping):
        profiles = calendar_model.get("expected_month_profiles", {})
        if isinstance(profiles, Mapping) and isinstance(profiles.get(yyyymm), Mapping):
            return dict(profiles[yyyymm])

    return None


def calendar_metrics_from_interval_rows(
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


def calendar_validation_row(metrics: Mapping[str, Any]) -> Dict[str, Any]:
    issues = metrics.get("validation_issues", [])
    expected = metrics.get("expected_month_profile", {})
    expected_hours = ""
    expected_intervals = ""

    if isinstance(expected, Mapping):
        expected_hours = expected.get("expected_operational_hours", "")
        expected_intervals = (
            expected.get("expected_15min_intervals_per_zone")
            or expected.get("expected_15min_intervals")
            or ""
        )

    return {
        "scope_name": metrics.get("scope_name", ""),
        "calendar_model": metrics.get("calendar_model", ""),
        "unique_operational_hours": metrics.get("unique_operational_hours", ""),
        "unique_operational_15min_intervals": metrics.get("unique_operational_15min_intervals", ""),
        "day_count": metrics.get("day_count", ""),
        "day_hour_distribution": json.dumps(metrics.get("day_hour_distribution", {}), ensure_ascii=False),
        "day_profile_counts": json.dumps(metrics.get("day_profile_counts", {}), ensure_ascii=False),
        "missing_quarter_count": metrics.get("missing_quarter_count", ""),
        "expected_operational_hours": expected_hours,
        "expected_15min_intervals": expected_intervals,
        "validation_status": "OK" if not issues else "ERROR",
        "validation_issues": json.dumps(issues, ensure_ascii=False),
    }


def configure_workbook_recalc_on_open(wb: Workbook) -> None:
    wb.calculation = CalcProperties(
        calcMode="auto",
        fullCalcOnLoad=True,
        forceFullCalc=True,
    )


def style_header(cell) -> None:
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill("solid", fgColor="1F4E78")
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    cell.border = Border(bottom=Side(style="thin", color="D9E2F3"))


def style_title(cell) -> None:
    cell.font = Font(bold=True, color="FFFFFF", size=12)
    cell.fill = PatternFill("solid", fgColor="404040")
    cell.alignment = Alignment(horizontal="left", vertical="center")


def autofit(ws, max_width: int = 42) -> None:
    for col_idx in range(1, ws.max_column + 1):
        max_len = 0

        for row_idx in range(1, min(ws.max_row, 1000) + 1):
            value = ws.cell(row=row_idx, column=col_idx).value
            if value is None:
                continue
            max_len = max(max_len, len(str(value)))

        ws.column_dimensions[get_column_letter(col_idx)].width = min(max(max_len + 2, 10), max_width)


def write_table(ws, headers: List[str], rows: Iterable[Dict[str, Any]]) -> None:
    for col_idx, header in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=header)
        style_header(cell)

    for row_idx, row in enumerate(rows, start=2):
        for col_idx, header in enumerate(headers, start=1):
            ws.cell(row=row_idx, column=col_idx, value=row.get(header, ""))

    ws.freeze_panes = "A2"
    autofit(ws)


def write_key_value_sheet(ws, title: str, rows: List[Tuple[str, Any]]) -> None:
    ws["A1"] = title
    style_title(ws["A1"])

    ws["A3"] = "Campo"
    ws["B3"] = "Valor"
    style_header(ws["A3"])
    style_header(ws["B3"])

    for row_idx, (key, value) in enumerate(rows, start=4):
        ws.cell(row=row_idx, column=1, value=key)
        ws.cell(row=row_idx, column=2, value=value)

    autofit(ws)


def safe_sheet_name(name: str) -> str:
    clean = re.sub(r"[:\\/?*\[\]]+", "_", name.strip())
    return clean[:31]


def load_modulation_table(
    path: Path,
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Tuple[List[Dict[str, Any]], Dict[str, float], Dict[str, str]]:
    rows = read_csv_normalized(path, delimiter=delimiter, encoding=encoding)
    available = set(rows[0].keys()) if rows else set()
    required = {"barra_pto_compra", "fm"}

    missing = required - available
    if missing:
        raise ValueError(
            f"Faltan columnas en modulación: {sorted(missing)} | "
            f"columnas detectadas={sorted(available)} | archivo={path}"
        )

    table_rows: List[Dict[str, Any]] = []
    norm_to_fm: Dict[str, float] = {}
    norm_to_display: Dict[str, str] = {}

    for row in rows:
        display_bar = str(row.get("barra_pto_compra", "")).strip()
        if not display_bar:
            continue

        normalized = normalize_text(display_bar)

        if normalized in norm_to_fm:
            raise ValueError(f"Barra duplicada en modulación: {display_bar}")

        fm = parse_float(row.get("fm", ""))
        norm_to_fm[normalized] = fm
        norm_to_display[normalized] = display_bar

        table_rows.append(
            {
                "Barra_Pto_Compra": display_bar,
                "fm": f"{fm:.12f}",
                "normalizada": normalized,
                "uso": "",
            }
        )

    table_rows.sort(key=lambda item: normalize_text(item["Barra_Pto_Compra"]))

    return table_rows, norm_to_fm, norm_to_display


def load_mai_15min(
    path: Path,
    *,
    zona: str,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Tuple[Dict[str, float], List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    rows = read_csv_normalized(path, delimiter=delimiter, encoding=encoding)

    if not rows:
        raise ValueError(f"MAi 15min sin filas: {path}")

    mai_by_interval: Dict[str, float] = {}
    interval_meta_by_key: Dict[str, Dict[str, Any]] = {}
    rows_out: List[Dict[str, Any]] = []

    for raw in rows:
        interval = infer_interval_from_operational_row(
            raw,
            source_name=str(path),
            default_zona=zona,
            treat_hora_as_operational=True,
        )

        intervalo_operacional = str(interval["intervalo_operacional"])
        mai_value = parse_float(
            get_first(
                raw,
                [
                    "mai_usd_mwh",
                    "MAi",
                    "mai",
                    "MAi_USD_MWh",
                    "mai_usd/MWh",
                ],
            )
        )

        if intervalo_operacional in mai_by_interval:
            raise ValueError(
                f"MAi duplicado para zona {zona} e intervalo_operacional "
                f"{intervalo_operacional}: {path}."
            )

        mai_by_interval[intervalo_operacional] = mai_value
        interval_meta_by_key[intervalo_operacional] = interval

        rows_out.append(
            {
                **interval,
                "zona": zona,
                "barra_oferta": get_first(raw, ["barra_oferta", "nombre_barra", "barra"]),
                "tension": get_first(raw, ["tension", "kv"]),
                "cmg_usd_mwh": get_first(raw, ["cmg_usd_mwh", "CMg", "cmg"]),
                "precio_contrato_usd_mwh": get_first(
                    raw,
                    ["precio_contrato_usd_mwh", "PCi", "pci", "precio_contrato"],
                ),
                "mai_usd_mwh": f"{mai_value:.12f}",
                "banda_ma": get_first(raw, ["banda_ma", "banda"]),
                "metodologia": get_first(raw, ["metodologia", "methodology"], METHODOLOGY_ID),
            }
        )

    rows_out.sort(key=interval_sort_key)

    return mai_by_interval, rows_out, interval_meta_by_key


def load_energy_15min(
    path: Path,
    *,
    zona: str,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    rows = read_csv_normalized(path, delimiter=delimiter, encoding=encoding)

    if not rows:
        raise ValueError(f"Energía punto compra 15min sin filas: {path}")

    aggregated: Dict[Tuple[str, str], Dict[str, Any]] = {}
    interval_meta_by_key: Dict[str, Dict[str, Any]] = {}

    for raw in rows:
        interval = infer_interval_from_operational_row(
            raw,
            source_name=str(path),
            default_zona=zona,
            treat_hora_as_operational=False,
        )

        intervalo_operacional = str(interval["intervalo_operacional"])
        interval_meta_by_key[intervalo_operacional] = interval

        barra = str(
            get_first(
                raw,
                ["barra_pto_compra", "Barra_Pto_Compra", "pto_compra", "barra"],
            )
        ).strip()

        if not barra:
            raise ValueError(f"Fila de energía sin barra punto de compra en {path}")

        energia_kwh = parse_float(
            get_first(
                raw,
                ["energia_pto_compra_kwh", "medida_3", "energia_kwh"],
            )
        )
        source_count = parse_optional_int(get_first(raw, ["source_rows_count"], 0)) or 0

        key = (intervalo_operacional, barra)

        if key not in aggregated:
            aggregated[key] = {
                **interval,
                "zona": zona,
                "barra_pto_compra": barra,
                "energia_pto_compra_kwh": 0.0,
                "source_rows_count": 0,
                "sign_convention": get_first(
                    raw,
                    ["sign_convention"],
                    "mantiene_signo_balance_kwh",
                ),
            }

        aggregated[key]["energia_pto_compra_kwh"] += energia_kwh
        aggregated[key]["source_rows_count"] += source_count

    energy_rows: List[Dict[str, Any]] = []
    rows_for_excel: List[Dict[str, Any]] = []

    for item in aggregated.values():
        energy_rows.append(
            {
                **{field: item.get(field, "") for field in OPERATIONAL_FIELDS},
                "zona": item["zona"],
                "barra_pto_compra": item["barra_pto_compra"],
                "energia_pto_compra_kwh": item["energia_pto_compra_kwh"],
                "source_rows_count": item["source_rows_count"],
                "sign_convention": item["sign_convention"],
            }
        )

        rows_for_excel.append(
            {
                **{field: item.get(field, "") for field in OPERATIONAL_FIELDS},
                "zona": item["zona"],
                "barra_pto_compra": item["barra_pto_compra"],
                "energia_pto_compra_kwh": f"{item['energia_pto_compra_kwh']:.12f}",
                "source_rows_count": item["source_rows_count"],
                "sign_convention": item["sign_convention"],
            }
        )

    energy_rows.sort(key=lambda row: (interval_sort_key(row), str(row["barra_pto_compra"])))
    rows_for_excel.sort(key=lambda row: (interval_sort_key(row), str(row["barra_pto_compra"])))

    return energy_rows, rows_for_excel, interval_meta_by_key


def build_dvc_15min_rows(
    *,
    zona: str,
    energy_rows: List[Dict[str, Any]],
    mai_by_interval: Dict[str, float],
    norm_to_fm: Dict[str, float],
    norm_to_display: Dict[str, str],
    fm_po: float,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []

    for energy_row in energy_rows:
        intervalo_operacional = str(energy_row["intervalo_operacional"])
        barra_raw = str(energy_row["barra_pto_compra"]).strip()
        barra_norm = normalize_text(barra_raw)

        if intervalo_operacional not in mai_by_interval:
            raise ValueError(
                f"No existe MAi 15min para zona {zona} intervalo_operacional {intervalo_operacional}"
            )

        if barra_norm not in norm_to_fm:
            raise ValueError(f"No existe fm de modulación para barra {barra_raw}")

        barra_display = norm_to_display[barra_norm]
        fm = norm_to_fm[barra_norm]
        factor_modulacion = fm / fm_po if abs(fm_po) > EPS else 0.0

        energia_kwh = float(energy_row["energia_pto_compra_kwh"])
        energia_eq_mwh = (energia_kwh * factor_modulacion) / -1000.0
        mai = float(mai_by_interval[intervalo_operacional])
        dvc = energia_eq_mwh * mai

        rows.append(
            {
                **{field: energy_row.get(field, "") for field in OPERATIONAL_FIELDS},
                "zona": zona,
                "barra_pto_compra": barra_display,
                "Barra_Pto_Compra": barra_display,
                "energia_pto_compra_kwh": f"{energia_kwh:.12f}",
                "fm": f"{fm:.12f}",
                "fm_po": f"{fm_po:.12f}",
                "factor_modulacion": f"{factor_modulacion:.12f}",
                "energia_eq_mwh": f"{energia_eq_mwh:.12f}",
                "mai_usd_mwh": f"{mai:.12f}",
                "dvc_usd": f"{dvc:.12f}",
                "source_rows_count": int(energy_row.get("source_rows_count") or 0),
                "metodologia_calculo": METHODOLOGY_ID,
                "sign_convention": "energia_eq_mwh = energia_pto_compra_kwh * (fm/fmPO) / -1000",
            }
        )

    rows.sort(key=lambda row: (interval_sort_key(row), str(row["zona"]), str(row["barra_pto_compra"])))

    return rows


def hourly_timestamp_reference(fecha_operacional: str, hora_operacional: int) -> Tuple[str, str]:
    if hora_operacional > 24:
        return "", "SI"

    op_date = parse_date_value(fecha_operacional)
    dt = datetime(op_date.year, op_date.month, op_date.day) + timedelta(hours=hora_operacional - 1)

    return dt.isoformat(timespec="minutes"), "NO"


def build_hourly_rows(
    *,
    dvc_15min_rows: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    acc: Dict[Tuple[str, int], Dict[str, float]] = defaultdict(
        lambda: {
            "energia_eq_z2_mwh": 0.0,
            "energia_eq_z3_mwh": 0.0,
            "dvc_z2_usd": 0.0,
            "dvc_z3_usd": 0.0,
        }
    )

    for row in dvc_15min_rows:
        key = (str(row["fecha_operacional"]), int(row["hora_operacional"]))
        zone = str(row["zona"]).upper()
        energia = parse_float(row["energia_eq_mwh"])
        dvc = parse_float(row["dvc_usd"])

        if zone == "Z2":
            acc[key]["energia_eq_z2_mwh"] += energia
            acc[key]["dvc_z2_usd"] += dvc
        elif zone == "Z3":
            acc[key]["energia_eq_z3_mwh"] += energia
            acc[key]["dvc_z3_usd"] += dvc
        else:
            raise ValueError(f"Zona no reconocida en DVC 15min: {zone}")

    hour_keys = sorted(acc.keys(), key=lambda key: (key[0], key[1]))
    hora_mes_map = {key: idx for idx, key in enumerate(hour_keys, start=1)}

    hourly_rows: List[Dict[str, Any]] = []
    maeq_rows: List[Dict[str, Any]] = []

    zero_energy_z2 = 0
    zero_energy_z3 = 0

    for key in hour_keys:
        fecha_operacional, hora_operacional = key
        item = acc[key]
        hora_mes = hora_mes_map[key]

        e_z2 = item["energia_eq_z2_mwh"]
        e_z3 = item["energia_eq_z3_mwh"]
        d_z2 = item["dvc_z2_usd"]
        d_z3 = item["dvc_z3_usd"]

        if abs(e_z2) > EPS:
            maeq_z2: Any = d_z2 / e_z2
            zero_z2 = "NO"
        else:
            maeq_z2 = ""
            zero_z2 = "SI"
            zero_energy_z2 += 1

        if abs(e_z3) > EPS:
            maeq_z3: Any = d_z3 / e_z3
            zero_z3 = "NO"
        else:
            maeq_z3 = ""
            zero_z3 = "SI"
            zero_energy_z3 += 1

        fecha_hora, timestamp_ambigua = hourly_timestamp_reference(fecha_operacional, hora_operacional)

        row = {
            "fecha_hora": fecha_hora,
            "fecha_operacional": fecha_operacional,
            "hora_operacional": hora_operacional,
            "hora_mes_operacional": hora_mes,
            "hora": hora_mes,
            "timestamp_referencia_hora": fecha_hora,
            "timestamp_referencia_ambigua": timestamp_ambigua,
            "energia_eq_z2_mwh": f"{e_z2:.12f}",
            "energia_eq_z3_mwh": f"{e_z3:.12f}",
            "energia_eq_total_mwh": f"{(e_z2 + e_z3):.12f}",
            "dvc_z2_usd": f"{d_z2:.12f}",
            "dvc_z3_usd": f"{d_z3:.12f}",
            "dvc_total_usd": f"{(d_z2 + d_z3):.12f}",
            "mai_eq_z2_usd_mwh": f"{maeq_z2:.12f}" if maeq_z2 != "" else "",
            "mai_eq_z3_usd_mwh": f"{maeq_z3:.12f}" if maeq_z3 != "" else "",
            "metodologia_calculo": METHODOLOGY_ID,
        }
        hourly_rows.append(row)

        maeq_rows.append(
            {
                "fecha_hora": fecha_hora,
                "fecha_operacional": fecha_operacional,
                "hora_operacional": hora_operacional,
                "hora_mes_operacional": hora_mes,
                "hora": hora_mes,
                "energia_eq_z2_mwh": f"{e_z2:.12f}",
                "energia_eq_z3_mwh": f"{e_z3:.12f}",
                "dvc_z2_usd": f"{d_z2:.12f}",
                "dvc_z3_usd": f"{d_z3:.12f}",
                "mai_eq_z2_usd_mwh": f"{maeq_z2:.12f}" if maeq_z2 != "" else "",
                "mai_eq_z3_usd_mwh": f"{maeq_z3:.12f}" if maeq_z3 != "" else "",
                "zero_energy_z2": zero_z2,
                "zero_energy_z3": zero_z3,
            }
        )

    metrics = {
        "zero_energy_hours_z2": zero_energy_z2,
        "zero_energy_hours_z3": zero_energy_z3,
        "hours": len(hourly_rows),
        "dvc_z2_usd": sum(parse_float(row["dvc_z2_usd"]) for row in hourly_rows),
        "dvc_z3_usd": sum(parse_float(row["dvc_z3_usd"]) for row in hourly_rows),
        "dvc_total_usd": sum(parse_float(row["dvc_total_usd"]) for row in hourly_rows),
        "energia_eq_z2_mwh": sum(parse_float(row["energia_eq_z2_mwh"]) for row in hourly_rows),
        "energia_eq_z3_mwh": sum(parse_float(row["energia_eq_z3_mwh"]) for row in hourly_rows),
        "energia_eq_total_mwh": sum(parse_float(row["energia_eq_total_mwh"]) for row in hourly_rows),
    }

    return hourly_rows, maeq_rows, metrics


def build_validation_rows(
    *,
    mai_z2_rows: List[Dict[str, Any]],
    mai_z3_rows: List[Dict[str, Any]],
    energy_z2_rows: List[Dict[str, Any]],
    energy_z3_rows: List[Dict[str, Any]],
    dvc_15min_z2_rows: List[Dict[str, Any]],
    dvc_15min_z3_rows: List[Dict[str, Any]],
    hourly_metrics: Dict[str, Any],
    modulation_missing: List[str],
    calendar_metrics: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    validations = [
        {
            "categoria": "metodologia",
            "validacion": "metodologia_calculo",
            "resultado": "OK",
            "detalle": f"{METHODOLOGY_ID} | {METHODOLOGY_EXTENSION_ID}",
        },
        {
            "categoria": "granularidad",
            "validacion": "MAi Z2 15min por intervalo_operacional",
            "resultado": "OK" if mai_z2_rows else "ERROR",
            "detalle": f"filas={len(mai_z2_rows)}",
        },
        {
            "categoria": "granularidad",
            "validacion": "MAi Z3 15min por intervalo_operacional",
            "resultado": "OK" if mai_z3_rows else "ERROR",
            "detalle": f"filas={len(mai_z3_rows)}",
        },
        {
            "categoria": "granularidad",
            "validacion": "Energia Z2 15min por intervalo_operacional",
            "resultado": "OK" if energy_z2_rows else "ERROR",
            "detalle": f"filas={len(energy_z2_rows)}",
        },
        {
            "categoria": "granularidad",
            "validacion": "Energia Z3 15min por intervalo_operacional",
            "resultado": "OK" if energy_z3_rows else "ERROR",
            "detalle": f"filas={len(energy_z3_rows)}",
        },
        {
            "categoria": "valorizacion",
            "validacion": "DVC 15min Z2",
            "resultado": "OK" if dvc_15min_z2_rows else "ERROR",
            "detalle": f"filas={len(dvc_15min_z2_rows)}",
        },
        {
            "categoria": "valorizacion",
            "validacion": "DVC 15min Z3",
            "resultado": "OK" if dvc_15min_z3_rows else "ERROR",
            "detalle": f"filas={len(dvc_15min_z3_rows)}",
        },
        {
            "categoria": "horario",
            "validacion": "DVC horario por fecha_operacional + hora_operacional",
            "resultado": "OK",
            "detalle": f"horas={hourly_metrics['hours']}",
        },
        {
            "categoria": "modulacion",
            "validacion": "Barras con fm",
            "resultado": "OK" if not modulation_missing else "ERROR",
            "detalle": ", ".join(modulation_missing),
        },
        {
            "categoria": "maeq",
            "validacion": "Horas energía cero Z2",
            "resultado": "INFO",
            "detalle": str(hourly_metrics["zero_energy_hours_z2"]),
        },
        {
            "categoria": "maeq",
            "validacion": "Horas energía cero Z3",
            "resultado": "INFO",
            "detalle": str(hourly_metrics["zero_energy_hours_z3"]),
        },
        {
            "categoria": "signo",
            "validacion": "Convención de signo",
            "resultado": "OK",
            "detalle": SIGN_CONVENTION["conversion_to_mwh_for_dvc"],
        },
    ]

    for metrics in calendar_metrics:
        validations.append(
            {
                "categoria": "calendario_operacional",
                "validacion": str(metrics.get("scope_name", "")),
                "resultado": "OK" if not metrics.get("validation_issues") else "ERROR",
                "detalle": (
                    f"horas={metrics.get('unique_operational_hours')}; "
                    f"intervalos={metrics.get('unique_operational_15min_intervals')}; "
                    f"distribucion_dias={metrics.get('day_hour_distribution')}"
                ),
            }
        )

    return validations


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Genera reporte DVC desde MAi 15min y energía punto compra 15min. "
            "Metodología: valoriza a 15min operacional y luego consolida a hora operacional."
        )
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--periodo", type=str, help="Periodo YYYY-MM o YYYYMM.")
    group.add_argument("--yymm", type=str, help="Periodo YYMM.")

    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Ruta config JSON. Default: <repo>/config/dvc_report_excel.json",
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
    yyyymm, yymm, _year, _month = period_ids(periodo_input)

    repo_root = find_project_root(Path(__file__).resolve().parent)

    cfg_path = (
        Path(args.config).resolve()
        if args.config
        else (repo_root / "config" / "dvc_report_excel.json").resolve()
    )
    cfg = load_json(cfg_path)
    LOGGER.info("Config cargado: %s", cfg_path)

    calendar_cfg_path, calendar_cfg = load_calendar_config(repo_root)
    expected_profile = expected_profile_for_period(calendar_cfg, yyyymm) if calendar_cfg else None
    LOGGER.info("Calendario operacional: %s", calendar_cfg_path)

    paths_cfg = cfg.get("paths") or {}
    processed_dir = resolve_path(repo_root, str(paths_cfg.get("processed_dir", "data/processed")))
    reports_dir = resolve_path(repo_root, str(paths_cfg.get("reports_dir", "reports")))
    inputs_monthly_dir = resolve_path(repo_root, str(paths_cfg.get("inputs_monthly_dir", "inputs/monthly")))

    input_cfg = cfg.get("input") or {}
    output_cfg = cfg.get("output") or {}

    delimiter = str(input_cfg.get("delimiter", ";"))
    encoding = str(input_cfg.get("encoding", "utf-8"))

    dvc_domain_subdir = str(input_cfg.get("domain_subdir", "dvc")).strip()

    pto_compra_15min_stage_subdir = str(
        input_cfg.get("pto_compra_15min_stage_subdir", "pto_compra_15min")
    ).strip()
    energia_15min_z2_name = format_template(
        str(input_cfg.get("energia_15min_z2_filename_template", "energia_pto_compra_15min__z2__{yyyymm}.csv")),
        yyyymm=yyyymm,
        yymm=yymm,
    )
    energia_15min_z3_name = format_template(
        str(input_cfg.get("energia_15min_z3_filename_template", "energia_pto_compra_15min__z3__{yyyymm}.csv")),
        yyyymm=yyyymm,
        yymm=yymm,
    )

    ma_domain_subdir = str(
        input_cfg.get(
            "ma_processed_domain_subdir",
            input_cfg.get("ma_domain_subdir", "ma"),
        )
    ).strip()
    ma_15min_stage_subdir = str(input_cfg.get("ma_15min_stage_subdir", "mai_15min")).strip()
    ma_15min_z2_name = format_template(
        str(input_cfg.get("ma_15min_z2_filename_template", "mai_15min__z2__{yyyymm}.csv")),
        yyyymm=yyyymm,
        yymm=yymm,
    )
    ma_15min_z3_name = format_template(
        str(input_cfg.get("ma_15min_z3_filename_template", "mai_15min__z3__{yyyymm}.csv")),
        yyyymm=yyyymm,
        yymm=yymm,
    )

    modulacion_subdir = str(input_cfg.get("modulacion_monthly_subdir", "dvc/modulacion")).strip()
    modulacion_name = format_template(
        str(input_cfg.get("modulacion_filename_template", "modulacion_puntos_compra__{yyyymm}.csv")),
        yyyymm=yyyymm,
        yymm=yymm,
    )

    reports_domain_subdir = str(output_cfg.get("reports_domain_subdir", "dvc")).strip()
    workbook_name = format_template(
        str(output_cfg.get("workbook_filename_template", "DVC_Licitacion2025_02__{yyyymm}.xlsx")),
        yyyymm=yyyymm,
        yymm=yymm,
    )
    dvc_15min_name = format_template(
        str(output_cfg.get("dvc_15min_filename_template", "dvc_15min__{yyyymm}.csv")),
        yyyymm=yyyymm,
        yymm=yymm,
    )
    dvc_hourly_name = format_template(
        str(
            output_cfg.get(
                "dvc_hourly_filename_template",
                output_cfg.get("hourly_csv_filename_template", "dvc_horario__{yyyymm}.csv"),
            )
        ),
        yyyymm=yyyymm,
        yymm=yymm,
    )
    summary_name = format_template(
        str(
            output_cfg.get(
                "summary_filename_template",
                output_cfg.get("summary_json_filename_template", "dvc_resumen__{yyyymm}.json"),
            )
        ),
        yyyymm=yyyymm,
        yymm=yymm,
    )
    manifest_name = format_template(
        str(output_cfg.get("manifest_filename_template", "DVC_Licitacion2025_02__{yyyymm}__manifest.json")),
        yyyymm=yyyymm,
        yymm=yymm,
    )

    sheet_names_cfg = output_cfg.get("sheet_names") or {}
    sheet_names = {
        "summary": sheet_names_cfg.get("summary", "Resumen_DVC"),
        "dvc_hourly": sheet_names_cfg.get("dvc_hourly", "DVC_Horario"),
        "maeq_hourly": sheet_names_cfg.get("maeq_hourly", "MAeq_Horario"),
        "dvc_15min_z2": sheet_names_cfg.get("dvc_15min_z2", "DVC_15min_Z2"),
        "dvc_15min_z3": sheet_names_cfg.get("dvc_15min_z3", "DVC_15min_Z3"),
        "energy_15min_z2": sheet_names_cfg.get("energy_15min_z2", "Energia_15min_Z2"),
        "energy_15min_z3": sheet_names_cfg.get("energy_15min_z3", "Energia_15min_Z3"),
        "mai_15min_z2": sheet_names_cfg.get("mai_15min_z2", "MAi_15min_Z2"),
        "mai_15min_z3": sheet_names_cfg.get("mai_15min_z3", "MAi_15min_Z3"),
        "modulation": sheet_names_cfg.get("modulation", "Modulacion"),
        "validations": sheet_names_cfg.get("validations", "Validaciones"),
        "calendar_validations": sheet_names_cfg.get("calendar_validations", "Valid_Calendario"),
    }

    energia_z2_path = (
        processed_dir / yyyymm / dvc_domain_subdir / pto_compra_15min_stage_subdir / energia_15min_z2_name
    ).resolve()
    energia_z3_path = (
        processed_dir / yyyymm / dvc_domain_subdir / pto_compra_15min_stage_subdir / energia_15min_z3_name
    ).resolve()
    mai_z2_path = (
        processed_dir / yyyymm / ma_domain_subdir / ma_15min_stage_subdir / ma_15min_z2_name
    ).resolve()
    mai_z3_path = (
        processed_dir / yyyymm / ma_domain_subdir / ma_15min_stage_subdir / ma_15min_z3_name
    ).resolve()
    modulacion_path = (
        inputs_monthly_dir / yyyymm / Path(modulacion_subdir) / modulacion_name
    ).resolve()

    out_dir = (reports_dir / reports_domain_subdir / yyyymm).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    out_xlsx = out_dir / workbook_name
    out_dvc_15min_csv = out_dir / dvc_15min_name
    out_dvc_hourly_csv = out_dir / dvc_hourly_name
    out_summary_json = out_dir / summary_name
    out_manifest = out_dir / manifest_name

    LOGGER.info("MAi 15min Z2: %s", mai_z2_path)
    LOGGER.info("MAi 15min Z3: %s", mai_z3_path)
    LOGGER.info("Energía punto compra 15min Z2: %s", energia_z2_path)
    LOGGER.info("Energía punto compra 15min Z3: %s", energia_z3_path)
    LOGGER.info("Modulación: %s", modulacion_path)

    mai_z2_map, mai_z2_rows, mai_z2_intervals = load_mai_15min(
        mai_z2_path,
        zona="Z2",
        delimiter=delimiter,
        encoding=encoding,
    )
    mai_z3_map, mai_z3_rows, mai_z3_intervals = load_mai_15min(
        mai_z3_path,
        zona="Z3",
        delimiter=delimiter,
        encoding=encoding,
    )

    energy_z2_rows, energy_z2_excel_rows, energy_z2_intervals = load_energy_15min(
        energia_z2_path,
        zona="Z2",
        delimiter=delimiter,
        encoding=encoding,
    )
    energy_z3_rows, energy_z3_excel_rows, energy_z3_intervals = load_energy_15min(
        energia_z3_path,
        zona="Z3",
        delimiter=delimiter,
        encoding=encoding,
    )

    modulation_rows, norm_to_fm, norm_to_display = load_modulation_table(
        modulacion_path,
        delimiter=delimiter,
        encoding=encoding,
    )

    bars_needed = {
        row["barra_pto_compra"]
        for row in energy_z2_rows + energy_z3_rows
    } | {"ALTO JAHUEL 220", "CHARRUA 220"}

    modulation_missing = sorted(
        bar for bar in bars_needed if normalize_text(bar) not in norm_to_fm
    )
    if modulation_missing:
        raise ValueError(f"Faltan factores de modulación para barras: {modulation_missing}")

    fm_po_z2 = norm_to_fm[normalize_text("ALTO JAHUEL 220")]
    fm_po_z3 = norm_to_fm[normalize_text("CHARRUA 220")]

    bars_needed_norm = {normalize_text(bar) for bar in bars_needed}
    for row in modulation_rows:
        normalized = str(row["normalizada"])
        if normalized == normalize_text("ALTO JAHUEL 220"):
            row["uso"] = "fmPO_Z2"
        elif normalized == normalize_text("CHARRUA 220"):
            row["uso"] = "fmPO_Z3"
        elif normalized in bars_needed_norm:
            row["uso"] = "punto_compra_utilizado"

    dvc_15min_z2_rows = build_dvc_15min_rows(
        zona="Z2",
        energy_rows=energy_z2_rows,
        mai_by_interval=mai_z2_map,
        norm_to_fm=norm_to_fm,
        norm_to_display=norm_to_display,
        fm_po=fm_po_z2,
    )
    dvc_15min_z3_rows = build_dvc_15min_rows(
        zona="Z3",
        energy_rows=energy_z3_rows,
        mai_by_interval=mai_z3_map,
        norm_to_fm=norm_to_fm,
        norm_to_display=norm_to_display,
        fm_po=fm_po_z3,
    )

    dvc_15min_all_rows = dvc_15min_z2_rows + dvc_15min_z3_rows
    dvc_15min_all_rows.sort(
        key=lambda row: (
            interval_sort_key(row),
            str(row["zona"]),
            str(row["barra_pto_compra"]),
        )
    )

    hour_mapping = assign_hora_mes_to_rows(dvc_15min_all_rows)
    assign_hora_mes_to_aux_rows(mai_z2_rows, hour_mapping)
    assign_hora_mes_to_aux_rows(mai_z3_rows, hour_mapping)
    assign_hora_mes_to_aux_rows(energy_z2_excel_rows, hour_mapping)
    assign_hora_mes_to_aux_rows(energy_z3_excel_rows, hour_mapping)

    hourly_rows, maeq_rows, hourly_metrics = build_hourly_rows(
        dvc_15min_rows=dvc_15min_all_rows,
    )

    calendar_metrics = [
        calendar_metrics_from_interval_rows(
            mai_z2_intervals.values(),
            scope_name="MAi_15min_Z2",
            expected_profile=expected_profile,
        ),
        calendar_metrics_from_interval_rows(
            mai_z3_intervals.values(),
            scope_name="MAi_15min_Z3",
            expected_profile=expected_profile,
        ),
        calendar_metrics_from_interval_rows(
            energy_z2_intervals.values(),
            scope_name="Energia_15min_Z2",
            expected_profile=expected_profile,
        ),
        calendar_metrics_from_interval_rows(
            energy_z3_intervals.values(),
            scope_name="Energia_15min_Z3",
            expected_profile=expected_profile,
        ),
        calendar_metrics_from_interval_rows(
            dvc_15min_z2_rows,
            scope_name="DVC_15min_Z2",
            expected_profile=expected_profile,
        ),
        calendar_metrics_from_interval_rows(
            dvc_15min_z3_rows,
            scope_name="DVC_15min_Z3",
            expected_profile=expected_profile,
        ),
    ]

    all_calendar_issues: List[Dict[str, Any]] = []
    for metrics in calendar_metrics:
        all_calendar_issues.extend(metrics.get("validation_issues", []))
    raise_if_critical(all_calendar_issues)

    calendar_validation_rows = [calendar_validation_row(metrics) for metrics in calendar_metrics]

    validation_rows = build_validation_rows(
        mai_z2_rows=mai_z2_rows,
        mai_z3_rows=mai_z3_rows,
        energy_z2_rows=energy_z2_rows,
        energy_z3_rows=energy_z3_rows,
        dvc_15min_z2_rows=dvc_15min_z2_rows,
        dvc_15min_z3_rows=dvc_15min_z3_rows,
        hourly_metrics=hourly_metrics,
        modulation_missing=modulation_missing,
        calendar_metrics=calendar_metrics,
    )

    summary = {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "yymm": yymm,
        "methodology": {
            "metodologia_calculo": METHODOLOGY_ID,
            "methodology_extension_id": METHODOLOGY_EXTENSION_ID,
            "granularidad_fuente": "15min",
            "granularidad_calculo": "15min",
            "granularidad_reporte": "1h_operacional",
            "primary_interval_key": "intervalo_operacional",
            "hourly_group_key": ["fecha_operacional", "hora_operacional"],
            "regla_valorizacion": "DVC_15min = MAi_15min * energia_eq_15min",
            "regla_consolidacion_horaria": (
                "DVC_h = suma(DVC_15min agrupado por fecha_operacional + hora_operacional)"
            ),
            "regla_mai_equivalente": "MAeq_h = DVC_h / energia_eq_h; si energia_eq_h = 0, queda vacío",
            "timestamp_policy": {
                "timestamp_intervalo": "auxiliary_only",
                "timestamp_is_primary_key": False,
                "rule": "No se usa timestamp calendario como clave primaria de cruce o agregación.",
            },
            "sign_convention": SIGN_CONVENTION,
        },
        "metrics": {
            "dvc_15min_rows_total": len(dvc_15min_all_rows),
            "dvc_15min_rows_z2": len(dvc_15min_z2_rows),
            "dvc_15min_rows_z3": len(dvc_15min_z3_rows),
            "hours": len(hourly_rows),
            "energia_eq_z2_mwh": hourly_metrics["energia_eq_z2_mwh"],
            "energia_eq_z3_mwh": hourly_metrics["energia_eq_z3_mwh"],
            "energia_eq_total_mwh": hourly_metrics["energia_eq_total_mwh"],
            "DVC_zona2_usd": hourly_metrics["dvc_z2_usd"],
            "DVC_zona3_usd": hourly_metrics["dvc_z3_usd"],
            "DVC_total_usd": hourly_metrics["dvc_total_usd"],
            "zero_energy_hours_z2": hourly_metrics["zero_energy_hours_z2"],
            "zero_energy_hours_z3": hourly_metrics["zero_energy_hours_z3"],
            "fmPO_Z2": fm_po_z2,
            "fmPO_Z3": fm_po_z3,
            "operational_hours_observed": len(hour_mapping),
            "operational_intervals_z2": calendar_metrics[4]["unique_operational_15min_intervals"],
            "operational_intervals_z3": calendar_metrics[5]["unique_operational_15min_intervals"],
            "day_hour_distribution_z2": calendar_metrics[4]["day_hour_distribution"],
            "day_hour_distribution_z3": calendar_metrics[5]["day_hour_distribution"],
        },
        "operational_calendar": {
            "calendar_config": str(calendar_cfg_path) if calendar_cfg_path else None,
            "expected_month_profile": expected_profile,
            "metrics": calendar_metrics,
        },
    }

    write_csv(out_dvc_15min_csv, DVC_15MIN_FIELDS, dvc_15min_all_rows, delimiter=delimiter)
    write_csv(out_dvc_hourly_csv, DVC_HOURLY_FIELDS, hourly_rows, delimiter=delimiter)
    out_summary_json.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    wb = Workbook()
    configure_workbook_recalc_on_open(wb)

    ws_summary = wb.active
    ws_summary.title = safe_sheet_name(sheet_names["summary"])

    summary_rows = [
        ("Periodo", yyyymm),
        ("Metodología cálculo", METHODOLOGY_ID),
        ("Extensión metodología", METHODOLOGY_EXTENSION_ID),
        ("Granularidad fuente", "15min"),
        ("Granularidad reporte", "1h operacional"),
        ("Clave 15min", "intervalo_operacional"),
        ("Clave horaria", "fecha_operacional + hora_operacional"),
        ("Horas operacionales observadas", summary["metrics"]["operational_hours_observed"]),
        ("DVC zona 2 [US$]", summary["metrics"]["DVC_zona2_usd"]),
        ("DVC zona 3 [US$]", summary["metrics"]["DVC_zona3_usd"]),
        ("DVC total [US$]", summary["metrics"]["DVC_total_usd"]),
        ("Energía equivalente Z2 [MWh]", summary["metrics"]["energia_eq_z2_mwh"]),
        ("Energía equivalente Z3 [MWh]", summary["metrics"]["energia_eq_z3_mwh"]),
        ("Energía equivalente total [MWh]", summary["metrics"]["energia_eq_total_mwh"]),
        ("fmPO Z2", fm_po_z2),
        ("fmPO Z3", fm_po_z3),
        ("Convención signo", SIGN_CONVENTION["conversion_to_mwh_for_dvc"]),
    ]
    write_key_value_sheet(ws_summary, "Resumen DVC", summary_rows)

    write_table(wb.create_sheet(safe_sheet_name(sheet_names["dvc_hourly"])), DVC_HOURLY_FIELDS, hourly_rows)
    write_table(wb.create_sheet(safe_sheet_name(sheet_names["maeq_hourly"])), MAEQ_FIELDS, maeq_rows)
    write_table(wb.create_sheet(safe_sheet_name(sheet_names["dvc_15min_z2"])), DVC_15MIN_FIELDS, dvc_15min_z2_rows)
    write_table(wb.create_sheet(safe_sheet_name(sheet_names["dvc_15min_z3"])), DVC_15MIN_FIELDS, dvc_15min_z3_rows)
    write_table(wb.create_sheet(safe_sheet_name(sheet_names["energy_15min_z2"])), ENERGY_SHEET_FIELDS, energy_z2_excel_rows)
    write_table(wb.create_sheet(safe_sheet_name(sheet_names["energy_15min_z3"])), ENERGY_SHEET_FIELDS, energy_z3_excel_rows)
    write_table(wb.create_sheet(safe_sheet_name(sheet_names["mai_15min_z2"])), MAI_SHEET_FIELDS, mai_z2_rows)
    write_table(wb.create_sheet(safe_sheet_name(sheet_names["mai_15min_z3"])), MAI_SHEET_FIELDS, mai_z3_rows)
    write_table(wb.create_sheet(safe_sheet_name(sheet_names["modulation"])), MODULATION_FIELDS, modulation_rows)
    write_table(wb.create_sheet(safe_sheet_name(sheet_names["validations"])), VALIDATION_FIELDS, validation_rows)
    write_table(
        wb.create_sheet(safe_sheet_name(sheet_names["calendar_validations"])),
        CALENDAR_VALIDATION_FIELDS,
        calendar_validation_rows,
    )

    wb.save(out_xlsx)

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "yymm": yymm,
        "methodology": summary["methodology"],
        "inputs": {
            "config": str(cfg_path),
            "calendar_config": str(calendar_cfg_path) if calendar_cfg_path else None,
            "mai_15min_z2": str(mai_z2_path),
            "mai_15min_z3": str(mai_z3_path),
            "energia_pto_compra_15min_z2": str(energia_z2_path),
            "energia_pto_compra_15min_z3": str(energia_z3_path),
            "modulacion": str(modulacion_path),
        },
        "outputs": {
            "workbook": str(out_xlsx),
            "dvc_15min_csv": str(out_dvc_15min_csv),
            "dvc_horario_csv": str(out_dvc_hourly_csv),
            "summary_json": str(out_summary_json),
            "manifest": str(out_manifest),
        },
        "schema": {
            "dvc_15min_fields": DVC_15MIN_FIELDS,
            "dvc_hourly_fields": DVC_HOURLY_FIELDS,
            "maeq_fields": MAEQ_FIELDS,
            "calendar_validation_fields": CALENDAR_VALIDATION_FIELDS,
        },
        "metrics": summary["metrics"],
        "operational_calendar": summary["operational_calendar"],
        "validations": validation_rows,
        "calendar_validations": calendar_validation_rows,
    }

    out_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    LOGGER.info("Reporte DVC 15min operacional OK")
    LOGGER.info("Workbook: %s", out_xlsx)
    LOGGER.info("DVC 15min CSV: %s", out_dvc_15min_csv)
    LOGGER.info("DVC horario CSV: %s", out_dvc_hourly_csv)
    LOGGER.info("Summary JSON: %s", out_summary_json)
    LOGGER.info("Manifest: %s", out_manifest)
    LOGGER.info("Horas operacionales: %s", summary["metrics"]["hours"])
    LOGGER.info("DVC total [US$]: %.6f", summary["metrics"]["DVC_total_usd"])


if __name__ == "__main__":
    main()