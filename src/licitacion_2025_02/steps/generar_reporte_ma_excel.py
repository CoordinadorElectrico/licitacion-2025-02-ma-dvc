#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import os
import re
import subprocess
import tempfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple
import base64

from openpyxl import load_workbook
from openpyxl.formula.translate import Translator
from openpyxl.workbook.properties import CalcProperties


LOGGER = logging.getLogger("ma_excel")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")

MONTHS_ES = [
    "", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"
]


# -----------------------------
# Helpers
# -----------------------------
def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def find_project_root(start: Path) -> Path:
    start = start.resolve()
    for p in [start] + list(start.parents):
        if (p / "src").is_dir():
            return p
    return start.parent


def period_ids(period: str) -> tuple[str, str]:
    """
    Devuelve:
      - yyyymm para carpetas  -> '202601'
      - yymm   para archivos  -> '2601'
    """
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


def year_month_from_yymm(yymm: str) -> Tuple[int, int]:
    m = YYMM_RE.match(yymm.strip())
    if not m:
        raise ValueError(f"YYMM inválido: {yymm}")
    yy = int(m.group("yy"))
    mm = int(m.group("mm"))
    if not (1 <= mm <= 12):
        raise ValueError(f"Mes inválido en YYMM: {yymm}")
    year = 2000 + yy
    return year, mm


def month_label_es(yymm: str) -> str:
    year, mm = year_month_from_yymm(yymm)
    return f"{MONTHS_ES[mm]} {year}"


def resolve_path(root: Path, maybe_rel: str) -> Path:
    p = Path(maybe_rel)
    return (root / p).resolve() if not p.is_absolute() else p.resolve()


def safe_sheet_name(name: str) -> str:
    # Excel: máximo 31 chars, sin : \ / ? * [ ]
    name = re.sub(r"[:\\/?*\[\]]+", "_", name.strip())
    return name[:31] if len(name) > 31 else name


def parse_number(value: Any) -> Any:
    """
    Convierte a int/float cuando corresponde; deja string si no es numérico.
    Excel debe recibir números reales para que las fórmulas operen bien.
    """
    if value is None:
        return ""
    s = str(value).strip()
    if s == "":
        return ""

    if re.fullmatch(r"-?\d+", s):
        try:
            return int(s)
        except Exception:
            return s

    if re.fullmatch(r"-?\d+(\.\d+)?", s):
        try:
            return float(s)
        except Exception:
            return s

    return s


def read_csv_dicts(
    path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Tuple[List[str], List[Dict[str, str]]]:
    enc = "utf-8-sig" if encoding.lower().replace("_", "-") == "utf-8" else encoding

    with path.open("r", encoding=enc, errors="replace", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado CSV: {path}")
        rows = list(reader)
        return list(reader.fieldnames), rows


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


def autofit_column(ws, col_letter: str, min_width: float = 10.0, max_width: float = 60.0) -> None:
    from openpyxl.utils import column_index_from_string, get_column_letter

    col_idx = column_index_from_string(col_letter)
    max_len = 0
    for r in range(1, ws.max_row + 1):
        v = ws.cell(row=r, column=col_idx).value
        if v is None:
            continue
        max_len = max(max_len, len(str(v)))
    width = min(max(min_width, max_len + 2), max_width)
    ws.column_dimensions[get_column_letter(col_idx)].width = width


def clear_data_area(ws, start_row: int = 2, end_col: int = 9) -> None:
    """
    Limpia A..I desde start_row.
    No toca J/K (fórmulas).
    """
    max_row = ws.max_row
    for r in range(start_row, max_row + 1):
        for c in range(1, end_col + 1):
            ws.cell(row=r, column=c).value = None


def clear_helper_columns(ws, start_col: int = 27, end_col: int = 31, start_row: int = 1) -> None:
    """
    Limpia columnas auxiliares AA:AE usadas para bandas del gráfico.
    """
    max_row = max(ws.max_row, start_row)
    for r in range(start_row, max_row + 1):
        for c in range(start_col, end_col + 1):
            ws.cell(row=r, column=c).value = None


def fill_values_from_csv(
    ws,
    csv_headers: List[str],
    csv_rows: List[Dict[str, str]],
    template_headers: List[str],
) -> int:
    csv_set = set(csv_headers)
    missing = [h for h in template_headers if h not in csv_set]
    if missing:
        raise ValueError(f"CSV no contiene columnas requeridas por plantilla: {missing}")

    for i, row in enumerate(csv_rows, start=2):
        for col_idx, h in enumerate(template_headers, start=1):
            ws.cell(row=i, column=col_idx, value=parse_number(row.get(h, "")))

    return len(csv_rows)


def fill_down_formulas(ws, start_row: int, end_row: int, col_letter: str) -> None:
    if end_row < start_row:
        return

    src_cell = f"{col_letter}{start_row}"
    src = ws[src_cell].value
    if not src or not isinstance(src, str) or not src.startswith("="):
        raise ValueError(f"No hay fórmula en {ws.title}!{src_cell} para rellenar hacia abajo.")

    for r in range(start_row + 1, end_row + 1):
        tgt_cell = f"{col_letter}{r}"
        ws[tgt_cell].value = Translator(src, origin=src_cell).translate_formula(tgt_cell)


def add_chart_cmg_vs_pci(ws, last_row: int) -> None:
    """
    CMg[USD/MWh] (G) vs PCi (J) con bandas PMM_e sutiles.
    """
    from openpyxl.chart import LineChart, Reference
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.drawing.line import LineProperties
    from openpyxl.chart.marker import Marker
    from openpyxl.utils import get_column_letter

    ws._charts = []

    if last_row < 3:
        return

    thresholds = [
        ("1.7x", 146.3324),
        ("1.5x", 129.1080),
        ("1.0x", 86.0720),
        ("0.5x", 43.0360),
        ("0.3x", 25.8216),
    ]

    start_col = 27  # AA
    end_col = start_col + len(thresholds) - 1
    clear_helper_columns(ws, start_col=start_col, end_col=end_col, start_row=1)

    for i, (label, value) in enumerate(thresholds):
        col = start_col + i
        ws.cell(row=1, column=col, value=label)
        for r in range(2, last_row + 1):
            ws.cell(row=r, column=col, value=float(value))
        ws.column_dimensions[get_column_letter(col)].hidden = True

    chart = LineChart()
    chart.title = "CMg[USD/MWh] vs PCi (bandas PMM_e)"
    chart.y_axis.title = "US$/MWh"
    chart.x_axis.title = "hora_correlativo"

    chart.visible_cells_only = False
    chart.plot_area.graphicalProperties = GraphicalProperties(solidFill="FFFFFF")
    chart.graphical_properties = GraphicalProperties(solidFill="FFFFFF")
    chart.y_axis.majorGridlines = None
    chart.y_axis.minorGridlines = None
    chart.x_axis.majorGridlines = None
    chart.x_axis.minorGridlines = None
    chart.legend = None

    cats = Reference(ws, min_col=1, min_row=2, max_row=last_row)
    chart.set_categories(cats)

    bands_data = Reference(
        ws,
        min_col=start_col,
        min_row=1,
        max_col=end_col,
        max_row=last_row,
    )
    chart.add_data(bands_data, titles_from_data=True)

    cmg_data = Reference(ws, min_col=7, min_row=1, max_row=last_row)   # G
    pci_data = Reference(ws, min_col=10, min_row=1, max_row=last_row)  # J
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

    for i in range(len(thresholds)):
        s = chart.series[i]
        line = ensure_line(s)
        color, width, dash = band_styles[i]
        line.solidFill = color
        line.width = width
        line.prstDash = dash
        no_markers(s)

    cmg_idx = len(thresholds)
    pci_idx = len(thresholds) + 1

    s_cmg = chart.series[cmg_idx]
    line = ensure_line(s_cmg)
    line.solidFill = "FF0000"
    line.width = 15000
    line.prstDash = "solid"
    no_markers(s_cmg)

    s_pci = chart.series[pci_idx]
    line = ensure_line(s_pci)
    line.solidFill = "0070C0"
    line.width = 15000
    line.prstDash = "solid"
    no_markers(s_pci)

    ws.add_chart(chart, "M2")


def create_sheet_from_base(wb, base_sheet_name: str, new_sheet_name: str):
    if base_sheet_name not in wb.sheetnames:
        raise ValueError(
            f"No existe hoja base '{base_sheet_name}' en la plantilla. "
            f"Hojas disponibles: {wb.sheetnames}"
        )

    base_ws = wb[base_sheet_name]
    new_ws = wb.copy_worksheet(base_ws)
    new_ws.title = safe_sheet_name(new_sheet_name)
    return new_ws


def configure_workbook_recalc_on_open(wb) -> None:
    """
    Marca el workbook para recálculo completo al abrir en Excel.
    """
    wb.calculation = CalcProperties(
        calcMode="auto",
        fullCalcOnLoad=True,
        forceFullCalc=True,
    )


def recalc_workbook_with_excel(workbook_path: Path, timeout_seconds: int = 300) -> None:
    """
    Recalcula y guarda el workbook usando Excel en segundo plano.
    Requiere Windows + Microsoft Excel instalado.

    Usa PowerShell con -EncodedCommand en UTF-16LE para evitar problemas
    de codificación en rutas con tildes o caracteres no ASCII.
    """
    if os.name != "nt":
        raise RuntimeError(
            "La automatización de Excel para recálculo solo está soportada en Windows."
        )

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
        # No todos los entornos/archivos lo requieren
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


def extract_mai_vector_from_recalculated_workbook(
    workbook_path: Path,
    sheet_name: str,
) -> List[Dict[str, Any]]:
    """
    Lee A, B, C y K desde el workbook ya recalculado.
    """
    wb = load_workbook(workbook_path, data_only=True)

    if sheet_name not in wb.sheetnames:
        raise ValueError(
            f"No existe hoja '{sheet_name}' en workbook recalculado. "
            f"Hojas disponibles: {wb.sheetnames}"
        )

    ws = wb[sheet_name]
    out: List[Dict[str, Any]] = []
    row_idx = 2

    while True:
        hora = ws[f"A{row_idx}"].value
        nombre_barra = ws[f"B{row_idx}"].value
        tension = ws[f"C{row_idx}"].value
        mai = ws[f"K{row_idx}"].value

        if hora is None:
            break

        if mai is None:
            raise ValueError(
                f"La hoja '{sheet_name}' sigue sin valor calculado en K{row_idx} después del recálculo automático."
            )

        out.append({
            "hora_correlativo": int(hora),
            "nombre_barra": nombre_barra,
            "tension": tension,
            "MAi": float(mai),
        })
        row_idx += 1

    return out


# -----------------------------
# CLI
# -----------------------------
def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=(
            "Genera reporte MA mensual desde plantilla Excel + CSV CMg horario (1h). "
            "Además recalcula el workbook automáticamente con Excel y exporta CSV técnicos "
            "del vector MAi para Z2 y Z3."
        )
    )
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--periodo", type=str, help="Periodo 'YYYY-MM' o 'YYYYMM' (ej: 2026-01).")
    g.add_argument("--yymm", type=str, help="YYMM directo (ej: 2601).")

    p.add_argument(
        "--template",
        type=str,
        default="templates/ma/MA_Licitacion2025_02_template.xlsx",
        help="Ruta a la plantilla oficial.",
    )
    p.add_argument(
        "--base-sheet",
        type=str,
        default="cmgYYMM_1h__BARRA",
        help="Nombre de la hoja base a copiar para cada barra.",
    )
    p.add_argument("--delimiter", type=str, default=";", help="Delimitador CSV.")
    p.add_argument("--encoding", type=str, default="utf-8", help="Encoding CSV.")
    p.add_argument("--keep-base-sheet", action="store_true", help="No borrar la hoja base al final.")
    p.add_argument("--log-level", type=str, default="INFO", help="DEBUG, INFO, WARNING, ERROR")
    return p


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

    template_path = resolve_path(repo_root, args.template)
    if not template_path.exists():
        raise FileNotFoundError(f"No existe plantilla: {template_path}")

    hourly_dir = (repo_root / "data" / "processed" / yyyymm / "ma" / "1h").resolve()
    if not hourly_dir.exists():
        raise FileNotFoundError(f"No existe directorio de CMg horario (1h): {hourly_dir}")

    out_dir = (repo_root / "reports" / "ma" / yyyymm).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    out_xlsx = (out_dir / f"MA_Licitacion2025_02__{yymm}.xlsx").resolve()
    out_manifest = (out_dir / f"MA_Licitacion2025_02__{yymm}__manifest.json").resolve()

    mai_dir = (repo_root / "data" / "processed" / yyyymm / "ma" / "mai").resolve()
    mai_dir.mkdir(parents=True, exist_ok=True)
    mai_z2_csv = (mai_dir / f"mai_1h__z2__{yyyymm}.csv").resolve()
    mai_z3_csv = (mai_dir / f"mai_1h__z3__{yyyymm}.csv").resolve()

    LOGGER.info("Plantilla: %s", template_path)
    LOGGER.info("Directorio input 1h: %s", hourly_dir)
    LOGGER.info("Salida Excel: %s", out_xlsx)
    LOGGER.info("Salida MAi Z2 CSV: %s", mai_z2_csv)
    LOGGER.info("Salida MAi Z3 CSV: %s", mai_z3_csv)

    wb = load_workbook(template_path)
    configure_workbook_recalc_on_open(wb)

    if "Mecanismo_Ajuste_Precios" not in wb.sheetnames:
        raise ValueError("La plantilla no contiene la hoja 'Mecanismo_Ajuste_Precios'.")

    ws_mech = wb["Mecanismo_Ajuste_Precios"]
    year, mm = year_month_from_yymm(yymm)
    ws_mech["M2"].value = date(year, mm, 1)
    ws_mech["M2"].number_format = "mmmm yyyy"
    autofit_column(ws_mech, "M", min_width=12, max_width=40)

    csvs = sorted(hourly_dir.glob(f"cmg{yymm}_1h__*.csv"))
    if not csvs:
        raise FileNotFoundError(
            f"No encontré CSVs horarios en: {hourly_dir} con patrón cmg{yymm}_1h__*.csv"
        )

    base_sheet = args.base_sheet
    if base_sheet not in wb.sheetnames:
        raise ValueError(
            f"No existe la hoja base '{base_sheet}' en la plantilla. "
            f"Hojas disponibles: {wb.sheetnames}"
        )

    results: List[Dict[str, Any]] = []

    for csv_path in csvs:
        new_sheet_name = csv_path.stem
        ws = create_sheet_from_base(wb, base_sheet_name=base_sheet, new_sheet_name=new_sheet_name)

        template_headers: List[str] = []
        for c in range(1, 10):  # A..I
            v = ws.cell(row=1, column=c).value
            if not v:
                raise ValueError(
                    f"Falta encabezado en hoja '{ws.title}' celda col {c} (A..I deben existir). "
                    f"Revisa la hoja base '{base_sheet}'."
                )
            template_headers.append(str(v).strip())

        clear_data_area(ws, start_row=2, end_col=9)

        csv_headers, csv_rows = read_csv_dicts(
            csv_path,
            delimiter=args.delimiter,
            encoding=args.encoding,
        )

        n = fill_values_from_csv(ws, csv_headers, csv_rows, template_headers)
        last_row = 1 + n

        fill_down_formulas(ws, start_row=2, end_row=last_row, col_letter="J")
        fill_down_formulas(ws, start_row=2, end_row=last_row, col_letter="K")

        add_chart_cmg_vs_pci(ws, last_row=last_row)
        ws.freeze_panes = "A2"

        results.append({
            "csv": str(csv_path),
            "sheet_created": ws.title,
            "rows_loaded": n,
            "last_row": last_row,
        })

        LOGGER.info("OK | %s -> hoja '%s' | filas=%s", csv_path.name, ws.title, n)

    if not args.keep_base_sheet:
        wb.remove(wb[base_sheet])
        LOGGER.info("Se eliminó hoja base '%s' (quedaba solo como fuente temporal).", base_sheet)

    wb.save(out_xlsx)

    LOGGER.info("Excel MA generado. Iniciando recálculo automático con Excel...")
    recalc_workbook_with_excel(out_xlsx)
    LOGGER.info("Recálculo automático OK.")

    ma_sheet_z2 = f"cmg{yymm}_1h__A.JAHUEL__220"
    ma_sheet_z3 = f"cmg{yymm}_1h__CHARRUA__220"

    mai_z2_rows = extract_mai_vector_from_recalculated_workbook(out_xlsx, ma_sheet_z2)
    mai_z3_rows = extract_mai_vector_from_recalculated_workbook(out_xlsx, ma_sheet_z3)

    write_csv(
        mai_z2_csv,
        ["hora_correlativo", "nombre_barra", "tension", "MAi"],
        mai_z2_rows,
        delimiter=args.delimiter,
    )
    write_csv(
        mai_z3_csv,
        ["hora_correlativo", "nombre_barra", "tension", "MAi"],
        mai_z3_rows,
        delimiter=args.delimiter,
    )

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "yymm": yymm,
        "month_label": month_text,
        "template": str(template_path),
        "inputs": {
            "hourly_dir": str(hourly_dir),
            "csvs": [str(p) for p in csvs],
            "base_sheet": base_sheet,
        },
        "outputs": {
            "xlsx": str(out_xlsx),
            "mai_z2_csv": str(mai_z2_csv),
            "mai_z3_csv": str(mai_z3_csv),
        },
        "loads": results,
        "recalc_engine": {
            "type": "Microsoft Excel COM (PowerShell)",
            "required_platform": "Windows",
        },
        "technical_exports": {
            "ma_sheet_z2": ma_sheet_z2,
            "ma_sheet_z3": ma_sheet_z3,
            "mai_z2_rows": len(mai_z2_rows),
            "mai_z3_rows": len(mai_z3_rows),
        },
    }
    out_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    LOGGER.info("REPORTE OK | %s", out_xlsx)
    LOGGER.info("CSV MAi Z2 OK | %s", mai_z2_csv)
    LOGGER.info("CSV MAi Z3 OK | %s", mai_z3_csv)
    LOGGER.info("MANIFEST OK | %s", out_manifest)


if __name__ == "__main__":
    main()