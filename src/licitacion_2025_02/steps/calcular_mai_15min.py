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
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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

OUTPUT_FIELDS = [
    "periodo",
    "yymm",
    "fecha",
    "hora",
    "cuarto_hora",
    "timestamp_intervalo",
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
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=delimiter)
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


def derive_template_value(
    *,
    header: str,
    source_row: Dict[str, Any],
    interval_index: int,
    target: Target,
) -> Any:
    """
    Devuelve el valor que debe cargarse en una columna A:I de la hoja base.

    Primero intenta coincidencia exacta con el CSV. Si no existe, deriva campos
    comunes como barra, tensión, correlativo, fecha, hora, minuto y CMg.
    """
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
    """
    Carga A:I en la hoja copiada desde la plantilla.

    La plantilla conserva las fórmulas originales en J/K. Este script solo
    cambia la granularidad de las filas cargadas: usa 15 minutos en vez de 1 hora.
    """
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
    """
    Recalcula y guarda el workbook usando Excel en segundo plano.

    Requiere Windows + Microsoft Excel instalado. Se usa PowerShell con
    -EncodedCommand en UTF-16LE para evitar problemas con rutas acentuadas.
    """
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
        # No todos los entornos lo requieren.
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

    formats = [
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%Y/%m/%d",
        "%d.%m.%Y",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue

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


def build_timestamp_intervalo(source_row: Dict[str, Any], interval_index: int) -> str:
    fecha_raw = extract_fecha_from_source(source_row)
    hora_raw = extract_hora_from_source(source_row)
    minuto = extract_minuto_from_source(source_row)

    fecha = parse_date_value(fecha_raw)
    hora_float = parse_float(hora_raw)

    if fecha is None or hora_float is None:
        return ""

    hora_int = int(hora_float)

    if minuto is None:
        qh = extract_cuarto_hora_from_source(source_row, interval_index)
        minuto = (qh - 1) * 15

    # En datos eléctricos es común que la hora venga como 1..24.
    # Se interpreta como hora de término o bloque horario y se lleva a inicio 0..23.
    if 1 <= hora_int <= 24:
        hour_start = hora_int - 1
    elif 0 <= hora_int <= 23:
        hour_start = hora_int
    else:
        return ""

    dt = datetime.combine(fecha, datetime.min.time()) + timedelta(
        hours=hour_start,
        minutes=minuto,
    )
    return dt.isoformat(timespec="minutes")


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

        fecha = extract_fecha_from_source(source_row)
        hora = extract_hora_from_source(source_row)
        cuarto_hora = extract_cuarto_hora_from_source(source_row, interval_index)
        timestamp_intervalo = build_timestamp_intervalo(source_row, interval_index)

        out.append(
            {
                "periodo": yyyymm,
                "yymm": yymm,
                "fecha": fecha,
                "hora": hora,
                "cuarto_hora": cuarto_hora,
                "timestamp_intervalo": timestamp_intervalo,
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

            csv_headers, csv_rows = read_csv_dicts(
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

            write_csv(run.output_path, OUTPUT_FIELDS, rows, delimiter=delimiter)

            zone_key = run.target.zona.lower()
            summary_by_zone[zone_key] = {
                "zona": zone_key,
                "barra_oferta": run.target.barra,
                "tension": int(run.target.tension),
                "input_path": str(run.input_path),
                "output_path": str(run.output_path),
                **summarize_rows(rows),
            }
            outputs[f"mai_15min_{zone_key}"] = str(run.output_path)

            LOGGER.info(
                "CSV MAi 15min OK | zona=%s | filas=%s | %s",
                zone_key,
                f"{len(rows):,}",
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
            "source_granularity": "15min",
            "output_granularity": "15min",
            "pmme_usd_mwh": PMME_USD_MWH,
            "pmme_limits": PMME_LIMITS,
            "zones": summary_by_zone,
        }

        manifest = {
            "created_at_utc": _utc_now_iso(),
            "script": str(Path(__file__).resolve()),
            "yyyymm": yyyymm,
            "yymm": yymm,
            "methodology": {
                "methodology_id": methodology_id,
                "source_granularity": "15min",
                "output_granularity": "15min",
                "calculation_engine": "Plantilla Excel MA, columnas J/K recalculadas con Microsoft Excel COM",
            },
            "configs": {
                "cmg_extract": str(cmg_config_path),
                "calculation_methodology": str(methodology_config_path),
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
            "parameters": {
                "pmme_usd_mwh": PMME_USD_MWH,
                "pmme_limits": PMME_LIMITS,
                "delimiter": delimiter,
                "encoding": encoding,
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