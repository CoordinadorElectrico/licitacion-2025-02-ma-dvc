#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import unicodedata
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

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

DVC_15MIN_FIELDS = [
    "fecha",
    "hora",
    "cuarto_hora",
    "timestamp_intervalo",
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
    "hora",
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
    "fecha",
    "hora",
    "cuarto_hora",
    "timestamp_intervalo",
    "zona",
    "barra_pto_compra",
    "energia_pto_compra_kwh",
    "source_rows_count",
    "sign_convention",
]

MAI_SHEET_FIELDS = [
    "fecha",
    "hora",
    "cuarto_hora",
    "timestamp_intervalo",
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
        return int(float(text))
    except ValueError:
        return None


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


def get_first(row: Dict[str, Any], candidates: List[str], default: Any = "") -> Any:
    for candidate in candidates:
        key = normalize_header(candidate)
        if key in row:
            value = row.get(key)
            if value not in (None, ""):
                return value
    return default


def parse_datetime_flexible(value: Any) -> datetime:
    text = str(value).strip()

    if not text:
        raise ValueError("Fecha/timestamp vacío.")

    try:
        return datetime.fromisoformat(text.replace("Z", ""))
    except ValueError:
        pass

    formats = [
        "%Y%m%d",
        "%d%m%Y",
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
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%Y/%m/%d",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue

    raise ValueError(f"No se pudo parsear fecha/timestamp: {value}")


def value_has_time_component(value: Any) -> bool:
    text = str(value).strip()
    if not text:
        return False
    return (":" in text) or ("T" in text.upper())


def canonical_interval(
    *,
    timestamp: Any = "",
    fecha: Any = "",
    fecha_medicion: Any = "",
    hora: Any = "",
    cuarto_hora: Any = "",
) -> Dict[str, Any]:
    """
    Normaliza un intervalo quinceminutal.

    Casos soportados:

    1) timestamp_intervalo ya viene completo:
       2026-02-01T00:15 -> se respeta.

    2) fecha viene como día calendario y columnas separadas hora/cuarto_hora:
       fecha=20260201, hora=1, cuarto_hora=1 -> 2026-02-01T00:00
       fecha=20260201, hora=1, cuarto_hora=2 -> 2026-02-01T00:15
       fecha=20260201, hora=2, cuarto_hora=1 -> 2026-02-01T01:00

    3) fecha_medicion viene como inicio de hora y cuarto_hora separado:
       2026-02-01 00:00 + cuarto_hora=3 -> 2026-02-01T00:30
    """
    timestamp_value = str(timestamp).strip()
    hora_value = parse_optional_int(hora)
    qh_value = parse_optional_int(cuarto_hora)

    if qh_value not in {1, 2, 3, 4}:
        qh_value = None

    raw_value = ""
    source_has_time = False

    if timestamp_value:
        raw_value = timestamp_value
        source_has_time = value_has_time_component(timestamp_value)
    else:
        if str(fecha).strip():
            raw_value = str(fecha).strip()
            source_has_time = value_has_time_component(raw_value)
        else:
            raw_value = str(fecha_medicion).strip()
            source_has_time = value_has_time_component(raw_value)

    dt = parse_datetime_flexible(raw_value)

    if timestamp_value and source_has_time:
        dt = dt.replace(second=0, microsecond=0)

        if qh_value is None:
            qh_value = (dt.minute // 15) + 1

    else:
        if hora_value is not None:
            if hora_value < 1:
                raise ValueError(f"Hora correlativa inválida: {hora}")

            hour_offset = hora_value - 1
            base_day = datetime(dt.year, dt.month, dt.day, 0, 0)
            dt = base_day + timedelta(hours=hour_offset)

        elif not source_has_time:
            dt = datetime(dt.year, dt.month, dt.day, 0, 0)

        if qh_value is not None:
            dt = dt.replace(minute=(qh_value - 1) * 15, second=0, microsecond=0)
        else:
            if dt.minute in {0, 15, 30, 45}:
                qh_value = (dt.minute // 15) + 1
            else:
                dt = dt.replace(minute=0, second=0, microsecond=0)
                qh_value = 1

    if dt.minute not in {0, 15, 30, 45}:
        if qh_value in {1, 2, 3, 4}:
            dt = dt.replace(minute=(qh_value - 1) * 15, second=0, microsecond=0)
        else:
            raise ValueError(f"Timestamp no cae en cuarto de hora: {dt.isoformat()}")

    qh = (dt.minute // 15) + 1
    hora_correlativa = ((dt.day - 1) * 24) + dt.hour + 1

    return {
        "fecha": dt.strftime("%Y-%m-%d"),
        "fecha_hora": dt.replace(minute=0).isoformat(timespec="minutes"),
        "hora": hora_correlativa,
        "cuarto_hora": qh,
        "timestamp_intervalo": dt.isoformat(timespec="minutes"),
    }


def hours_in_month(year: int, month: int) -> List[Dict[str, Any]]:
    dt = datetime(year, month, 1, 0, 0)

    if month == 12:
        dt_end = datetime(year + 1, 1, 1, 0, 0)
    else:
        dt_end = datetime(year, month + 1, 1, 0, 0)

    out: List[Dict[str, Any]] = []

    while dt < dt_end:
        out.append(
            {
                "fecha_hora": dt.isoformat(timespec="minutes"),
                "hora": ((dt.day - 1) * 24) + dt.hour + 1,
            }
        )
        dt += timedelta(hours=1)

    return out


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

        for row_idx in range(1, min(ws.max_row, 5000) + 1):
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
) -> Tuple[Dict[str, float], List[Dict[str, Any]]]:
    rows = read_csv_normalized(path, delimiter=delimiter, encoding=encoding)

    if not rows:
        raise ValueError(f"MAi 15min sin filas: {path}")

    mai_by_timestamp: Dict[str, float] = {}
    rows_out: List[Dict[str, Any]] = []

    for raw in rows:
        interval = canonical_interval(
            timestamp=get_first(raw, ["timestamp_intervalo", "timestamp", "datetime"]),
            fecha=get_first(raw, ["fecha"]),
            fecha_medicion=get_first(raw, ["Fecha_Medicion", "fecha_medicion"]),
            hora=get_first(raw, ["hora", "hora_correlativo", "Hora"]),
            cuarto_hora=get_first(raw, ["cuarto_hora", "Cuarto de Hora", "qh"]),
        )

        timestamp = str(interval["timestamp_intervalo"])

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

        if timestamp in mai_by_timestamp:
            raise ValueError(
                f"MAi duplicado para zona {zona} y timestamp {timestamp}: {path}. "
                f"Revisa columnas fecha/hora/cuarto_hora/timestamp_intervalo."
            )

        mai_by_timestamp[timestamp] = mai_value

        rows_out.append(
            {
                "fecha": interval["fecha"],
                "hora": interval["hora"],
                "cuarto_hora": interval["cuarto_hora"],
                "timestamp_intervalo": timestamp,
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

    rows_out.sort(key=lambda item: str(item["timestamp_intervalo"]))
    return mai_by_timestamp, rows_out


def load_energy_15min(
    path: Path,
    *,
    zona: str,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    rows = read_csv_normalized(path, delimiter=delimiter, encoding=encoding)

    if not rows:
        raise ValueError(f"Energía punto compra 15min sin filas: {path}")

    aggregated: Dict[Tuple[str, str], Dict[str, Any]] = {}
    rows_for_excel: List[Dict[str, Any]] = []

    for raw in rows:
        interval = canonical_interval(
            timestamp=get_first(raw, ["timestamp_intervalo", "timestamp", "datetime"]),
            fecha=get_first(raw, ["fecha"]),
            fecha_medicion=get_first(raw, ["Fecha_Medicion", "fecha_medicion"]),
            hora=get_first(raw, ["hora", "hora_correlativo", "Hora"]),
            cuarto_hora=get_first(raw, ["cuarto_hora", "Cuarto de Hora", "qh"]),
        )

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

        key = (str(interval["timestamp_intervalo"]), barra)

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

    for item in aggregated.values():
        energy_rows.append(
            {
                "fecha": item["fecha"],
                "hora": item["hora"],
                "cuarto_hora": item["cuarto_hora"],
                "timestamp_intervalo": item["timestamp_intervalo"],
                "zona": item["zona"],
                "barra_pto_compra": item["barra_pto_compra"],
                "energia_pto_compra_kwh": item["energia_pto_compra_kwh"],
                "source_rows_count": item["source_rows_count"],
                "sign_convention": item["sign_convention"],
            }
        )

        rows_for_excel.append(
            {
                "fecha": item["fecha"],
                "hora": item["hora"],
                "cuarto_hora": item["cuarto_hora"],
                "timestamp_intervalo": item["timestamp_intervalo"],
                "zona": item["zona"],
                "barra_pto_compra": item["barra_pto_compra"],
                "energia_pto_compra_kwh": f"{item['energia_pto_compra_kwh']:.12f}",
                "source_rows_count": item["source_rows_count"],
                "sign_convention": item["sign_convention"],
            }
        )

    energy_rows.sort(key=lambda row: (str(row["timestamp_intervalo"]), str(row["barra_pto_compra"])))
    rows_for_excel.sort(key=lambda row: (str(row["timestamp_intervalo"]), str(row["barra_pto_compra"])))

    return energy_rows, rows_for_excel


def build_dvc_15min_rows(
    *,
    zona: str,
    energy_rows: List[Dict[str, Any]],
    mai_by_timestamp: Dict[str, float],
    norm_to_fm: Dict[str, float],
    norm_to_display: Dict[str, str],
    fm_po: float,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []

    for energy_row in energy_rows:
        timestamp = str(energy_row["timestamp_intervalo"])
        barra_raw = str(energy_row["barra_pto_compra"]).strip()
        barra_norm = normalize_text(barra_raw)

        if timestamp not in mai_by_timestamp:
            raise ValueError(f"No existe MAi 15min para zona {zona} timestamp {timestamp}")

        if barra_norm not in norm_to_fm:
            raise ValueError(f"No existe fm de modulación para barra {barra_raw}")

        barra_display = norm_to_display[barra_norm]
        fm = norm_to_fm[barra_norm]
        factor_modulacion = fm / fm_po if abs(fm_po) > EPS else 0.0

        energia_kwh = float(energy_row["energia_pto_compra_kwh"])
        energia_eq_mwh = (energia_kwh * factor_modulacion) / -1000.0
        mai = float(mai_by_timestamp[timestamp])
        dvc = energia_eq_mwh * mai

        rows.append(
            {
                "fecha": energy_row["fecha"],
                "hora": int(energy_row["hora"]),
                "cuarto_hora": int(energy_row["cuarto_hora"]),
                "timestamp_intervalo": timestamp,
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

    rows.sort(
        key=lambda row: (
            str(row["timestamp_intervalo"]),
            str(row["zona"]),
            str(row["barra_pto_compra"]),
        )
    )

    return rows


def build_hourly_rows(
    *,
    year: int,
    month: int,
    dvc_15min_rows: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, Any]]:
    acc: Dict[int, Dict[str, float]] = defaultdict(
        lambda: {
            "energia_eq_z2_mwh": 0.0,
            "energia_eq_z3_mwh": 0.0,
            "dvc_z2_usd": 0.0,
            "dvc_z3_usd": 0.0,
        }
    )
    fecha_hora_by_hour = {item["hora"]: item["fecha_hora"] for item in hours_in_month(year, month)}

    for row in dvc_15min_rows:
        hour = int(row["hora"])
        zone = str(row["zona"]).upper()
        energia = parse_float(row["energia_eq_mwh"])
        dvc = parse_float(row["dvc_usd"])

        if zone == "Z2":
            acc[hour]["energia_eq_z2_mwh"] += energia
            acc[hour]["dvc_z2_usd"] += dvc
        elif zone == "Z3":
            acc[hour]["energia_eq_z3_mwh"] += energia
            acc[hour]["dvc_z3_usd"] += dvc
        else:
            raise ValueError(f"Zona no reconocida en DVC 15min: {zone}")

    hourly_rows: List[Dict[str, Any]] = []
    maeq_rows: List[Dict[str, Any]] = []

    zero_energy_z2 = 0
    zero_energy_z3 = 0

    for hour_item in hours_in_month(year, month):
        hour = int(hour_item["hora"])
        item = acc[hour]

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

        row = {
            "fecha_hora": fecha_hora_by_hour[hour],
            "hora": hour,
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
                "fecha_hora": fecha_hora_by_hour[hour],
                "hora": hour,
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
) -> List[Dict[str, Any]]:
    validations = [
        {
            "categoria": "metodologia",
            "validacion": "metodologia_calculo",
            "resultado": "OK",
            "detalle": METHODOLOGY_ID,
        },
        {
            "categoria": "granularidad",
            "validacion": "MAi Z2 15min",
            "resultado": "OK" if mai_z2_rows else "ERROR",
            "detalle": f"filas={len(mai_z2_rows)}",
        },
        {
            "categoria": "granularidad",
            "validacion": "MAi Z3 15min",
            "resultado": "OK" if mai_z3_rows else "ERROR",
            "detalle": f"filas={len(mai_z3_rows)}",
        },
        {
            "categoria": "granularidad",
            "validacion": "Energia Z2 15min",
            "resultado": "OK" if energy_z2_rows else "ERROR",
            "detalle": f"filas={len(energy_z2_rows)}",
        },
        {
            "categoria": "granularidad",
            "validacion": "Energia Z3 15min",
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

    return validations


def format_template(template: str, *, yyyymm: str, yymm: str) -> str:
    return template.format(yyyymm=yyyymm, yymm=yymm)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Genera reporte DVC desde MAi 15min y energía punto compra 15min. "
            "Metodología: valoriza a 15min y luego consolida a hora."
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
    yyyymm, yymm, year, month = period_ids(periodo_input)

    repo_root = find_project_root(Path(__file__).resolve().parent)

    cfg_path = (
        Path(args.config).resolve()
        if args.config
        else (repo_root / "config" / "dvc_report_excel.json").resolve()
    )
    cfg = load_json(cfg_path)
    LOGGER.info("Config cargado: %s", cfg_path)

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

    mai_z2_map, mai_z2_rows = load_mai_15min(
        mai_z2_path,
        zona="Z2",
        delimiter=delimiter,
        encoding=encoding,
    )
    mai_z3_map, mai_z3_rows = load_mai_15min(
        mai_z3_path,
        zona="Z3",
        delimiter=delimiter,
        encoding=encoding,
    )

    energy_z2_rows, energy_z2_excel_rows = load_energy_15min(
        energia_z2_path,
        zona="Z2",
        delimiter=delimiter,
        encoding=encoding,
    )
    energy_z3_rows, energy_z3_excel_rows = load_energy_15min(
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
        mai_by_timestamp=mai_z2_map,
        norm_to_fm=norm_to_fm,
        norm_to_display=norm_to_display,
        fm_po=fm_po_z2,
    )
    dvc_15min_z3_rows = build_dvc_15min_rows(
        zona="Z3",
        energy_rows=energy_z3_rows,
        mai_by_timestamp=mai_z3_map,
        norm_to_fm=norm_to_fm,
        norm_to_display=norm_to_display,
        fm_po=fm_po_z3,
    )

    dvc_15min_all_rows = dvc_15min_z2_rows + dvc_15min_z3_rows
    dvc_15min_all_rows.sort(
        key=lambda row: (
            str(row["timestamp_intervalo"]),
            str(row["zona"]),
            str(row["barra_pto_compra"]),
        )
    )

    hourly_rows, maeq_rows, hourly_metrics = build_hourly_rows(
        year=year,
        month=month,
        dvc_15min_rows=dvc_15min_all_rows,
    )

    validation_rows = build_validation_rows(
        mai_z2_rows=mai_z2_rows,
        mai_z3_rows=mai_z3_rows,
        energy_z2_rows=energy_z2_rows,
        energy_z3_rows=energy_z3_rows,
        dvc_15min_z2_rows=dvc_15min_z2_rows,
        dvc_15min_z3_rows=dvc_15min_z3_rows,
        hourly_metrics=hourly_metrics,
        modulation_missing=modulation_missing,
    )

    summary = {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "yymm": yymm,
        "methodology": {
            "metodologia_calculo": METHODOLOGY_ID,
            "granularidad_fuente": "15min",
            "granularidad_calculo": "15min",
            "granularidad_reporte": "1h",
            "regla_valorizacion": "DVC_15min = MAi_15min * energia_eq_15min",
            "regla_consolidacion_horaria": "DVC_h = suma(DVC_15min dentro de la hora)",
            "regla_mai_equivalente": "MAeq_h = DVC_h / energia_eq_h; si energia_eq_h = 0, queda vacío",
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
        ("Granularidad fuente", "15min"),
        ("Granularidad reporte", "1h"),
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

    wb.save(out_xlsx)

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "yymm": yymm,
        "methodology": {
            "metodologia_calculo": METHODOLOGY_ID,
            "granularidad_fuente": "15min",
            "granularidad_calculo": "15min",
            "granularidad_reporte": "1h",
            "descripcion": (
                "La valorización se realiza por intervalo quinceminutal. "
                "La salida horaria corresponde a consolidación posterior de valores 15min."
            ),
            "sign_convention": SIGN_CONVENTION,
        },
        "inputs": {
            "config": str(cfg_path),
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
        },
        "metrics": summary["metrics"],
        "validations": validation_rows,
    }

    out_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    LOGGER.info("Reporte DVC 15min OK")
    LOGGER.info("Workbook: %s", out_xlsx)
    LOGGER.info("DVC 15min CSV: %s", out_dvc_15min_csv)
    LOGGER.info("DVC horario CSV: %s", out_dvc_hourly_csv)
    LOGGER.info("Summary JSON: %s", out_summary_json)
    LOGGER.info("Manifest: %s", out_manifest)
    LOGGER.info("DVC total [US$]: %.6f", summary["metrics"]["DVC_total_usd"])


if __name__ == "__main__":
    main()