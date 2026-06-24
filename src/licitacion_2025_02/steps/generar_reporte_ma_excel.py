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
import unicodedata
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import load_workbook
from openpyxl.formula.translate import Translator
from openpyxl.workbook.properties import CalcProperties


LOGGER = logging.getLogger("ma_excel")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")

MONTHS_ES = [
    "",
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
]

PMME_THRESHOLDS = [
    ("1.7x", 146.3324),
    ("1.5x", 129.1080),
    ("1.0x", 86.0720),
    ("0.5x", 43.0360),
    ("0.3x", 25.8216),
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


def period_ids(period: str) -> tuple[str, str]:
    """
    Devuelve:
      - yyyymm para carpetas -> '202602'
      - yymm para archivos   -> '2602'
    """
    value = period.strip()

    match = PERIOD_RE.match(value)
    if match:
        yyyy = match.group("y")
        mm = match.group("m")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    match = YYYYMM_RE.match(value)
    if match:
        yyyy = match.group("y")
        mm = match.group("m")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    match = YYMM_RE.match(value)
    if match:
        yy = match.group("yy")
        mm = match.group("mm")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"20{yy}{mm}", f"{yy}{mm}"

    raise ValueError(
        f"Formato de periodo no reconocido: '{period}'. Usa 'YYYY-MM', 'YYYYMM' o 'YYMM'."
    )


def year_month_from_yymm(yymm: str) -> Tuple[int, int]:
    match = YYMM_RE.match(yymm.strip())
    if not match:
        raise ValueError(f"YYMM inválido: {yymm}")

    yy = int(match.group("yy"))
    mm = int(match.group("mm"))

    if not (1 <= mm <= 12):
        raise ValueError(f"Mes inválido en YYMM: {yymm}")

    return 2000 + yy, mm


def month_label_es(yymm: str) -> str:
    year, month = year_month_from_yymm(yymm)
    return f"{MONTHS_ES[month]} {year}"


def resolve_path(root: Path, maybe_rel: str) -> Path:
    path = Path(maybe_rel)
    return (root / path).resolve() if not path.is_absolute() else path.resolve()


def normalize_key(value: Any) -> str:
    text = str(value).strip().lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text


def safe_filename(value: Any) -> str:
    text = str(value).strip()
    return re.sub(r"[^A-Za-z0-9._-]+", "_", text)


def safe_sheet_name(name: str) -> str:
    name = re.sub(r"[:\\/?*\[\]]+", "_", name.strip())
    return name[:31] if len(name) > 31 else name


def parse_number(value: Any) -> Any:
    if value is None:
        return ""

    text = str(value).strip()
    if text == "":
        return ""

    numeric_text = text.replace(",", ".")

    if re.fullmatch(r"-?\d+", numeric_text):
        try:
            return int(numeric_text)
        except Exception:
            return text

    if re.fullmatch(r"-?\d+(\.\d+)?", numeric_text):
        try:
            return float(numeric_text)
        except Exception:
            return text

    return text


def read_csv_dicts(
    path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Tuple[List[str], List[Dict[str, str]]]:
    if not path.exists():
        raise FileNotFoundError(f"No existe CSV de entrada: {path}")

    enc = "utf-8-sig" if encoding.lower().replace("_", "-") == "utf-8" else encoding

    with path.open("r", encoding=enc, errors="replace", newline="") as file:
        reader = csv.DictReader(file, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado CSV: {path}")

        rows = list(reader)
        return list(reader.fieldnames), rows


def row_lookup(row: Dict[str, Any]) -> Dict[str, str]:
    return {normalize_key(key): key for key in row.keys()}


def get_by_candidates(row: Dict[str, Any], candidates: List[str]) -> Any:
    lookup = row_lookup(row)

    for candidate in candidates:
        normalized = normalize_key(candidate)
        if normalized in lookup:
            return row.get(lookup[normalized])

    return ""


def find_value_containing(row: Dict[str, Any], fragments: List[str]) -> Any:
    lookup = row_lookup(row)
    normalized_fragments = [normalize_key(fragment) for fragment in fragments]

    for normalized_key, original_key in lookup.items():
        if all(fragment in normalized_key for fragment in normalized_fragments):
            value = row.get(original_key)
            if value not in (None, ""):
                return value

    return ""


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


def infer_zone(target: Dict[str, Any]) -> str:
    if target.get("zona") is not None and str(target.get("zona")).strip():
        return str(target["zona"]).strip().lower()

    barra = normalize_barra(target.get("barra", ""))

    if barra == "A.JAHUEL":
        return "z2"

    if barra == "CHARRUA":
        return "z3"

    raise ValueError(f"No se pudo inferir zona para target: {target}")


def load_targets(cmg_config: Dict[str, Any]) -> List[Dict[str, Any]]:
    targets_cfg = cmg_config.get("targets") or []

    if not isinstance(targets_cfg, list) or not targets_cfg:
        raise ValueError("No se encontraron targets en config/cmg_extract.json")

    targets: List[Dict[str, Any]] = []

    for item in targets_cfg:
        if not isinstance(item, dict):
            raise ValueError(f"Target inválido en config: {item}")

        if "barra" not in item or "tension" not in item:
            raise ValueError(f"Target incompleto en config: {item}")

        barra = str(item["barra"]).strip()
        tension = int(float(str(item["tension"]).replace(",", ".")))
        zona = infer_zone(item)
        role = str(item.get("role")).strip() if item.get("role") is not None else None

        targets.append(
            {
                "barra": barra,
                "tension": tension,
                "zona": zona,
                "role": role,
            }
        )

    return targets


def configure_workbook_recalc_on_open(wb) -> None:
    wb.calculation = CalcProperties(
        calcMode="auto",
        fullCalcOnLoad=True,
        forceFullCalc=True,
    )


def recalc_workbook_with_excel(workbook_path: Path, timeout_seconds: int = 300) -> None:
    """
    Recalcula y guarda el workbook usando Excel en segundo plano.

    Requiere Windows + Microsoft Excel instalado.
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


def autofit_column(ws, col_letter: str, min_width: float = 10.0, max_width: float = 60.0) -> None:
    from openpyxl.utils import column_index_from_string, get_column_letter

    col_idx = column_index_from_string(col_letter)
    max_len = 0

    for row_idx in range(1, ws.max_row + 1):
        value = ws.cell(row=row_idx, column=col_idx).value
        if value is None:
            continue
        max_len = max(max_len, len(str(value)))

    width = min(max(min_width, max_len + 2), max_width)
    ws.column_dimensions[get_column_letter(col_idx)].width = width


def clear_data_area(ws, start_row: int = 2, end_col: int = 9) -> None:
    max_row = ws.max_row

    for row_idx in range(start_row, max_row + 1):
        for col_idx in range(1, end_col + 1):
            ws.cell(row=row_idx, column=col_idx).value = None


def clear_helper_columns(ws, start_col: int = 27, end_col: int = 31, start_row: int = 1) -> None:
    max_row = max(ws.max_row, start_row)

    for row_idx in range(start_row, max_row + 1):
        for col_idx in range(start_col, end_col + 1):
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


def create_sheet_from_base(wb, base_sheet_name: str, new_sheet_name: str):
    if base_sheet_name not in wb.sheetnames:
        raise ValueError(
            f"No existe hoja base '{base_sheet_name}' en la plantilla. "
            f"Hojas disponibles: {wb.sheetnames}"
        )

    final_name = safe_sheet_name(new_sheet_name)

    if final_name in wb.sheetnames:
        del wb[final_name]

    base_ws = wb[base_sheet_name]
    new_ws = wb.copy_worksheet(base_ws)
    new_ws.title = final_name
    return new_ws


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


def derive_template_value(
    *,
    header: str,
    source_row: Dict[str, Any],
    interval_index: int,
    target: Dict[str, Any],
) -> Any:
    """
    Carga en A:I los valores requeridos por la plantilla.

    Se intenta usar coincidencia directa con encabezados. Si la columna no
    existe en el CSV 15min, se derivan campos comunes como correlativo,
    barra, tensión, fecha, hora, minuto, cuarto de hora y CMg.
    """
    if header in source_row:
        return parse_number(source_row.get(header, ""))

    lookup = row_lookup(source_row)
    normalized_header = normalize_key(header)

    if normalized_header in lookup:
        return parse_number(source_row.get(lookup[normalized_header], ""))

    if normalized_header in {"hora_correlativo", "correlativo", "intervalo_correlativo"}:
        return interval_index

    if normalized_header in {"nombre_barra", "barra", "barra_oferta"}:
        return target["barra"]

    if normalized_header in {"tension", "kv"}:
        return int(target["tension"])

    if "fecha" in normalized_header:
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

    if normalized_header in {"hora", "hora_medicion", "hora_medida"}:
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

    if "minuto" in normalized_header:
        value = get_by_candidates(
            source_row,
            [
                "minuto",
                "Minuto",
                "MINUTO",
            ],
        )
        return parse_number(value)

    if "cuarto" in normalized_header:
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

    if "cmg" in normalized_header or "costo_marginal" in normalized_header:
        value = find_value_containing(source_row, ["cmg"])
        if value in (None, ""):
            value = find_value_containing(source_row, ["costo", "marginal"])
        return parse_number(value)

    return ""


def fill_values_from_csv_15min(
    ws,
    csv_rows: List[Dict[str, str]],
    template_headers: List[str],
    target: Dict[str, Any],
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


def add_chart_cmg_vs_pci(ws, last_row: int) -> None:
    """
    Gráfico informativo CMg[USD/MWh] vs PCi, con bandas PMM_e.

    La serie puede ser quinceminutal. No se utiliza como insumo del DVC.
    """
    from openpyxl.chart import LineChart, Reference
    from openpyxl.chart.marker import Marker
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.drawing.line import LineProperties
    from openpyxl.utils import get_column_letter

    ws._charts = []

    if last_row < 3:
        return

    start_col = 27
    end_col = start_col + len(PMME_THRESHOLDS) - 1

    clear_helper_columns(ws, start_col=start_col, end_col=end_col, start_row=1)

    for index, (label, value) in enumerate(PMME_THRESHOLDS):
        col_idx = start_col + index
        ws.cell(row=1, column=col_idx, value=label)

        for row_idx in range(2, last_row + 1):
            ws.cell(row=row_idx, column=col_idx, value=float(value))

        ws.column_dimensions[get_column_letter(col_idx)].hidden = True

    chart = LineChart()
    chart.title = "CMg[USD/MWh] vs PCi (serie 15min)"
    chart.y_axis.title = "US$/MWh"
    chart.x_axis.title = "intervalo_quinceminutal"

    chart.visible_cells_only = False
    chart.plot_area.graphicalProperties = GraphicalProperties(solidFill="FFFFFF")
    chart.graphical_properties = GraphicalProperties(solidFill="FFFFFF")
    chart.y_axis.majorGridlines = None
    chart.y_axis.minorGridlines = None
    chart.x_axis.majorGridlines = None
    chart.x_axis.minorGridlines = None
    chart.legend = None

    categories = Reference(ws, min_col=1, min_row=2, max_row=last_row)
    chart.set_categories(categories)

    bands_data = Reference(
        ws,
        min_col=start_col,
        min_row=1,
        max_col=end_col,
        max_row=last_row,
    )
    chart.add_data(bands_data, titles_from_data=True)

    cmg_data = Reference(ws, min_col=7, min_row=1, max_row=last_row)
    pci_data = Reference(ws, min_col=10, min_row=1, max_row=last_row)

    chart.add_data(cmg_data, titles_from_data=True)
    chart.add_data(pci_data, titles_from_data=True)

    def ensure_line(series):
        if series.graphicalProperties is None:
            series.graphicalProperties = GraphicalProperties()
        if series.graphicalProperties.line is None:
            series.graphicalProperties.line = LineProperties()
        return series.graphicalProperties.line

    def no_markers(series):
        series.marker = Marker(symbol="none")

    band_styles = [
        ("BFBFBF", 10000, "sysDash"),
        ("C9C9C9", 10000, "sysDash"),
        ("E6E6E6", 7500, "sysDot"),
        ("C9C9C9", 10000, "sysDash"),
        ("BFBFBF", 10000, "sysDash"),
    ]

    for index in range(len(PMME_THRESHOLDS)):
        series = chart.series[index]
        line = ensure_line(series)
        color, width, dash = band_styles[index]
        line.solidFill = color
        line.width = width
        line.prstDash = dash
        no_markers(series)

    cmg_idx = len(PMME_THRESHOLDS)
    pci_idx = len(PMME_THRESHOLDS) + 1

    cmg_series = chart.series[cmg_idx]
    cmg_line = ensure_line(cmg_series)
    cmg_line.solidFill = "FF0000"
    cmg_line.width = 15000
    cmg_line.prstDash = "solid"
    no_markers(cmg_series)

    pci_series = chart.series[pci_idx]
    pci_line = ensure_line(pci_series)
    pci_line.solidFill = "0070C0"
    pci_line.width = 15000
    pci_line.prstDash = "solid"
    no_markers(pci_series)

    ws.add_chart(chart, "M2")


def set_month_in_template(wb, yymm: str) -> None:
    if "Mecanismo_Ajuste_Precios" not in wb.sheetnames:
        raise ValueError("La plantilla no contiene la hoja 'Mecanismo_Ajuste_Precios'.")

    year, month = year_month_from_yymm(yymm)
    ws_mech = wb["Mecanismo_Ajuste_Precios"]
    ws_mech["M2"].value = date(year, month, 1)
    ws_mech["M2"].number_format = "mmmm yyyy"
    autofit_column(ws_mech, "M", min_width=12, max_width=40)


def input_cmg_15min_path(
    *,
    processed_dir: Path,
    yyyymm: str,
    yymm: str,
    target: Dict[str, Any],
    cmg_config: Dict[str, Any],
) -> Path:
    output_cfg = cmg_config.get("output") or {}

    domain_subdir = str(output_cfg.get("domain_subdir", "ma")).strip()
    stage_subdir_15min = str(output_cfg.get("stage_subdir_15min", "15min")).strip()
    template_15min = str(output_cfg.get("template_15min", "{base}__{barra}__{tension}.csv"))

    filename = template_15min.format(
        base=f"cmg{yymm}_15min",
        barra=safe_filename(target["barra"]),
        tension=safe_filename(str(target["tension"])),
        yyyymm=yyyymm,
        yymm=yymm,
    )

    return (processed_dir / yyyymm / domain_subdir / stage_subdir_15min / filename).resolve()


def input_mai_15min_path(
    *,
    processed_dir: Path,
    yyyymm: str,
    target: Dict[str, Any],
    cmg_config: Dict[str, Any],
) -> Path:
    output_cfg = cmg_config.get("output") or {}

    domain_subdir = str(output_cfg.get("domain_subdir", "ma")).strip()
    stage_subdir_mai_15min = str(output_cfg.get("stage_subdir_mai_15min", "mai_15min")).strip()

    zona = str(target["zona"]).lower()

    if zona == "z2":
        template = str(output_cfg.get("template_mai_15min_z2", "mai_15min__z2__{yyyymm}.csv"))
    elif zona == "z3":
        template = str(output_cfg.get("template_mai_15min_z3", "mai_15min__z3__{yyyymm}.csv"))
    else:
        template = f"mai_15min__{zona}__{{yyyymm}}.csv"

    filename = template.format(yyyymm=yyyymm)

    return (processed_dir / yyyymm / domain_subdir / stage_subdir_mai_15min / filename).resolve()


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Genera reporte MA mensual con vista quinceminutal. "
            "El MAi productivo debe ser generado previamente por calcular_mai_15min.py."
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
        help="Ruta a plantilla oficial. Default: paths.template_ma_path del config.",
    )
    parser.add_argument(
        "--base-sheet",
        type=str,
        default="cmgYYMM_1h__BARRA",
        help=(
            "Hoja base de la plantilla que contiene estructura A:I y fórmulas J/K. "
            "El nombre mantiene referencia histórica, pero el reporte generado usa datos 15min."
        ),
    )
    parser.add_argument("--delimiter", type=str, default=None, help="Override delimitador CSV.")
    parser.add_argument("--encoding", type=str, default=None, help="Override encoding CSV.")
    parser.add_argument("--keep-base-sheet", action="store_true", help="No borrar la hoja base al final.")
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
    month_text = month_label_es(yymm)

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
    reports_dir = resolve_path(repo_root, str(paths_cfg.get("reports_dir", "reports")))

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

    out_dir = (reports_dir / "ma" / yyyymm).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    out_xlsx = (out_dir / f"MA_Licitacion2025_02__{yymm}.xlsx").resolve()
    out_manifest = (out_dir / f"MA_Licitacion2025_02__{yymm}__manifest.json").resolve()

    LOGGER.info("Periodo: %s", yyyymm)
    LOGGER.info("Config CMg: %s", cmg_config_path)
    LOGGER.info("Config metodología: %s", methodology_config_path)
    LOGGER.info("Metodología: %s", methodology_id)
    LOGGER.info("Plantilla: %s", template_path)
    LOGGER.info("Salida Excel: %s", out_xlsx)

    wb = load_workbook(template_path)
    configure_workbook_recalc_on_open(wb)
    set_month_in_template(wb, yymm)

    base_sheet = args.base_sheet

    if base_sheet not in wb.sheetnames:
        raise ValueError(
            f"No existe la hoja base '{base_sheet}' en la plantilla. "
            f"Hojas disponibles: {wb.sheetnames}"
        )

    loads: List[Dict[str, Any]] = []
    mai_15min_inputs: Dict[str, str] = {}

    for target in targets:
        csv_path = input_cmg_15min_path(
            processed_dir=processed_dir,
            yyyymm=yyyymm,
            yymm=yymm,
            target=target,
            cmg_config=cmg_config,
        )
        mai_path = input_mai_15min_path(
            processed_dir=processed_dir,
            yyyymm=yyyymm,
            target=target,
            cmg_config=cmg_config,
        )

        if not csv_path.exists():
            raise FileNotFoundError(
                f"No existe CMg 15min para reporte MA: {csv_path}. "
                "Ejecuta antes extraer_cmg_barras.py."
            )

        if not mai_path.exists():
            raise FileNotFoundError(
                f"No existe MAi 15min productivo: {mai_path}. "
                "Ejecuta antes calcular_mai_15min.py."
            )

        csv_headers, csv_rows = read_csv_dicts(
            csv_path,
            delimiter=delimiter,
            encoding=encoding,
        )

        if not csv_rows:
            raise ValueError(f"CSV CMg 15min sin filas: {csv_path}")

        sheet_name = csv_path.stem
        ws = create_sheet_from_base(wb, base_sheet_name=base_sheet, new_sheet_name=sheet_name)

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

        add_chart_cmg_vs_pci(ws, last_row=last_row)
        ws.freeze_panes = "A2"

        zone_key = str(target["zona"]).lower()
        mai_15min_inputs[zone_key] = str(mai_path)

        loads.append(
            {
                "zona": zone_key,
                "barra": target["barra"],
                "tension": int(target["tension"]),
                "cmg_15min_csv": str(csv_path),
                "mai_15min_csv": str(mai_path),
                "sheet_created": ws.title,
                "rows_loaded": rows_loaded,
                "last_row": last_row,
                "csv_headers": csv_headers,
            }
        )

        LOGGER.info(
            "OK | %s -> hoja '%s' | zona=%s | filas=%s",
            csv_path.name,
            ws.title,
            zone_key,
            f"{rows_loaded:,}",
        )

    if not args.keep_base_sheet:
        wb.remove(wb[base_sheet])
        LOGGER.info("Se eliminó hoja base '%s' del reporte final.", base_sheet)

    wb.save(out_xlsx)

    LOGGER.info("Excel MA generado. Iniciando recálculo automático con Excel...")
    recalc_workbook_with_excel(out_xlsx)
    LOGGER.info("Recálculo automático OK.")

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "yymm": yymm,
        "month_label": month_text,
        "script": str(Path(__file__).resolve()),
        "methodology": {
            "methodology_id": methodology_id,
            "source_granularity": "15min",
            "report_granularity": "15min_workbook_view",
            "productive_mai_source": "mai_15min",
            "hourly_cmg_role": "legacy_diagnostic",
            "report_role": "reporte_ma_quinceminutal",
            "note": (
                "Este reporte se construye con CMg 15min. "
                "Los CSV MAi productivos son generados por calcular_mai_15min.py. "
                "Este script no exporta mai_1h como insumo productivo."
            ),
        },
        "configs": {
            "cmg_extract": str(cmg_config_path),
            "calculation_methodology": str(methodology_config_path),
        },
        "template": {
            "path": str(template_path),
            "base_sheet": base_sheet,
        },
        "inputs": {
            "cmg_15min": [item["cmg_15min_csv"] for item in loads],
            "mai_15min": mai_15min_inputs,
        },
        "outputs": {
            "xlsx": str(out_xlsx),
            "manifest": str(out_manifest),
        },
        "loads": loads,
        "recalc_engine": {
            "type": "Microsoft Excel COM (PowerShell)",
            "required_platform": "Windows",
        },
        "legacy": {
            "exports_mai_1h": False,
            "uses_cmg_1h_as_productive_source": False,
            "legacy_1h_outputs_kept_only_if_preexisting": True,
        },
    }

    out_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    LOGGER.info("REPORTE MA OK | %s", out_xlsx)
    LOGGER.info("MANIFEST OK | %s", out_manifest)
    LOGGER.info("MAi productivo referenciado desde: %s", mai_15min_inputs)


if __name__ == "__main__":
    main()