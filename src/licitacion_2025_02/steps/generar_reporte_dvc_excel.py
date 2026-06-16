#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Border, Side, Alignment
from openpyxl.utils import get_column_letter
from openpyxl.workbook.properties import CalcProperties


LOGGER = logging.getLogger("dvc_excel")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")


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
        raise FileNotFoundError(f"No existe: {path}")
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"El JSON está vacío: {path}")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"El JSON debe ser un objeto raíz: {path}")
    return data


def resolve_path(root: Path, maybe_rel: str) -> Path:
    p = Path(maybe_rel)
    return (root / p).resolve() if not p.is_absolute() else p.resolve()


def period_ids(period: str) -> tuple[str, str, int, int]:
    s = period.strip()

    m = PERIOD_RE.match(s)
    if m:
        yyyy = int(m.group("y"))
        mm = int(m.group("m"))
        if not (1 <= mm <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm:02d}", f"{str(yyyy)[2:]}{mm:02d}", yyyy, mm

    m = YYYYMM_RE.match(s)
    if m:
        yyyy = int(m.group("y"))
        mm = int(m.group("m"))
        if not (1 <= mm <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm:02d}", f"{str(yyyy)[2:]}{mm:02d}", yyyy, mm

    m = YYMM_RE.match(s)
    if m:
        yyyy = 2000 + int(m.group("yy"))
        mm = int(m.group("mm"))
        if not (1 <= mm <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm:02d}", f"{str(yyyy)[2:]}{mm:02d}", yyyy, mm

    raise ValueError(f"Periodo no reconocido: {period}")


def normalize_text(value: Any) -> str:
    s = str(value).strip()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.upper()
    s = re.sub(r"\s+", " ", s).strip()
    return s


def read_csv_rows(path: Path, delimiter: str = ";", encoding: str = "utf-8") -> List[Dict[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"No existe: {path}")
    enc = "utf-8-sig" if encoding.lower().replace("_", "-") == "utf-8" else encoding
    with path.open("r", encoding=enc, errors="replace", newline="") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado CSV: {path}")
        return list(reader)


def write_csv(path: Path, fieldnames: List[str], rows: List[Dict[str, Any]], delimiter: str = ";") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=delimiter)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def style_header(cell) -> None:
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill("solid", fgColor="1F4E78")
    cell.alignment = Alignment(horizontal="center", vertical="center")
    thin = Side(style="thin", color="D9E2F3")
    cell.border = Border(bottom=thin)


def style_section_header(cell) -> None:
    cell.font = Font(bold=True, color="FFFFFF")
    cell.fill = PatternFill("solid", fgColor="404040")
    cell.alignment = Alignment(horizontal="left", vertical="center")


def autofit(ws, extra: int = 2, max_width: int = 28) -> None:
    for col_idx in range(1, ws.max_column + 1):
        max_len = 0
        for row_idx in range(1, ws.max_row + 1):
            value = ws.cell(row=row_idx, column=col_idx).value
            if value is None:
                continue
            max_len = max(max_len, len(str(value)))
        ws.column_dimensions[get_column_letter(col_idx)].width = min(max_len + extra, max_width)


def configure_workbook_recalc_on_open(wb) -> None:
    wb.calculation = CalcProperties(
        calcMode="auto",
        fullCalcOnLoad=True,
        forceFullCalc=True,
    )


def load_mai_vector_from_csv(
    csv_path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> List[Dict[str, Any]]:
    rows = read_csv_rows(csv_path, delimiter=delimiter, encoding=encoding)
    required = {"hora_correlativo", "nombre_barra", "tension", "MAi"}
    available = set(rows[0].keys()) if rows else set()
    missing = required - available
    if missing:
        raise ValueError(f"Faltan columnas en {csv_path.name}: {sorted(missing)}")

    out = []
    for r in rows:
        out.append({
            "hora_correlativo": int(float(str(r["hora_correlativo"]).strip())),
            "nombre_barra": str(r["nombre_barra"]).strip(),
            "tension": str(r["tension"]).strip(),
            "MAi": float(str(r["MAi"]).strip() or "0"),
        })

    out.sort(key=lambda x: x["hora_correlativo"])
    return out


def load_energy_matrix(
    csv_path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Tuple[List[int], List[str], Dict[Tuple[int, str], float]]:
    rows = read_csv_rows(csv_path, delimiter=delimiter, encoding=encoding)
    required = {"Barra_Pto_Compra", "Hora", "Fecha_Medicion", "medida_3"}
    available = set(rows[0].keys()) if rows else set()
    missing = required - available
    if missing:
        raise ValueError(f"Faltan columnas en {csv_path.name}: {sorted(missing)}")

    bars = sorted({str(r["Barra_Pto_Compra"]).strip() for r in rows})
    hours = sorted({int(float(str(r["Hora"]).strip())) for r in rows})

    values: Dict[Tuple[int, str], float] = {}
    for r in rows:
        hora = int(float(str(r["Hora"]).strip()))
        bar = str(r["Barra_Pto_Compra"]).strip()
        val = float(str(r["medida_3"]).strip() or "0")
        values[(hora, bar)] = val

    return hours, bars, values


def load_modulation_table(
    path: Path,
    bars_needed: List[str],
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Tuple[List[Tuple[str, float]], Dict[str, float], Dict[str, str]]:
    rows = read_csv_rows(path, delimiter=delimiter, encoding=encoding)
    required = {"Barra_Pto_Compra", "fm"}
    available = set(rows[0].keys()) if rows else set()
    missing = required - available
    if missing:
        raise ValueError(f"Faltan columnas en modulación: {sorted(missing)}")

    norm_to_fm: Dict[str, float] = {}
    norm_to_display: Dict[str, str] = {}
    all_rows_sorted: List[Tuple[str, float]] = []

    for r in rows:
        display_bar = str(r["Barra_Pto_Compra"]).strip()
        norm_bar = normalize_text(display_bar)
        fm = float(str(r["fm"]).strip() or "0")

        if norm_bar in norm_to_fm:
            raise ValueError(f"Barra duplicada en modulación (normalizada): {display_bar}")

        norm_to_fm[norm_bar] = fm
        norm_to_display[norm_bar] = display_bar
        all_rows_sorted.append((display_bar, fm))

    all_rows_sorted.sort(key=lambda x: normalize_text(x[0]))

    missing_bars = []
    for bar in bars_needed:
        if normalize_text(bar) not in norm_to_fm:
            missing_bars.append(bar)

    if missing_bars:
        raise ValueError(f"Faltan factores de modulación para barras: {sorted(missing_bars)}")

    return all_rows_sorted, norm_to_fm, norm_to_display


def canonicalize_energy_matrix(
    bars: List[str],
    values: Dict[Tuple[int, str], float],
    norm_to_display: Dict[str, str],
) -> Tuple[List[str], Dict[Tuple[int, str], float]]:
    canonical_values: Dict[Tuple[int, str], float] = {}

    for (hora, raw_bar), val in values.items():
        norm_bar = normalize_text(raw_bar)
        if norm_bar not in norm_to_display:
            raise ValueError(f"No existe barra en modulación para normalizar: {raw_bar}")
        canonical_bar = norm_to_display[norm_bar]
        canonical_values[(hora, canonical_bar)] = canonical_values.get((hora, canonical_bar), 0.0) + val

    canonical_bars = sorted(
        {norm_to_display[normalize_text(b)] for b in bars},
        key=lambda x: normalize_text(x),
    )

    return canonical_bars, canonical_values


def write_simple_table(ws, headers: List[str], rows: List[List[Any]]) -> None:
    for col_idx, header in enumerate(headers, start=1):
        ws.cell(row=1, column=col_idx, value=header)
        style_header(ws.cell(row=1, column=col_idx))

    for row_idx, row_values in enumerate(rows, start=2):
        for col_idx, value in enumerate(row_values, start=1):
            ws.cell(row=row_idx, column=col_idx, value=value)

    ws.freeze_panes = "A2"
    autofit(ws)


def write_transposed_energy_sheet(
    ws,
    hours: List[int],
    bars: List[str],
    values: Dict[Tuple[int, str], float],
) -> None:
    ws["A1"] = "Hora"
    style_header(ws["A1"])

    for col_idx, bar in enumerate(bars, start=2):
        ws.cell(row=1, column=col_idx, value=bar)
        style_header(ws.cell(row=1, column=col_idx))

    for row_idx, hora in enumerate(hours, start=2):
        ws.cell(row=row_idx, column=1, value=hora)
        for col_idx, bar in enumerate(bars, start=2):
            ws.cell(row=row_idx, column=col_idx, value=values.get((hora, bar), 0.0))

    ws.freeze_panes = "B2"
    autofit(ws, max_width=22)


def write_modulation_sheet(
    ws,
    modulation_rows: List[Tuple[str, float]],
    fm_po_z2: float,
    fm_po_z3: float,
) -> None:
    ws["A1"] = "Barra_Pto_Compra"
    ws["B1"] = "fm"
    style_header(ws["A1"])
    style_header(ws["B1"])

    for idx, (bar, fm) in enumerate(modulation_rows, start=2):
        ws.cell(row=idx, column=1, value=bar)
        ws.cell(row=idx, column=2, value=fm)

    ws["D1"] = "Parametro"
    ws["E1"] = "Valor"
    style_header(ws["D1"])
    style_header(ws["E1"])

    ws["D2"] = "fmPO_Z2"
    ws["E2"] = fm_po_z2
    ws["D3"] = "fmPO_Z3"
    ws["E3"] = fm_po_z3

    ws.freeze_panes = "A2"
    autofit(ws)


def write_modulated_sheet(
    ws,
    raw_sheet_name: str,
    bars: List[str],
    hours: List[int],
    fm_lookup_last_row: int,
    fm_po_cell: str,
) -> None:
    ws["A1"] = "Hora"
    style_header(ws["A1"])

    for col_idx, bar in enumerate(bars, start=2):
        ws.cell(row=1, column=col_idx, value=bar)
        style_header(ws.cell(row=1, column=col_idx))

    for row_idx, hora in enumerate(hours, start=2):
        ws.cell(row=row_idx, column=1, value=hora)
        for col_idx, _bar in enumerate(bars, start=2):
            col_letter = get_column_letter(col_idx)
            raw_ref = f"'{raw_sheet_name}'!{col_letter}{row_idx}"
            header_ref = f"{col_letter}$1"
            fm_formula = (
                f"INDEX(Modulacion!$B$2:$B${fm_lookup_last_row},"
                f"MATCH({header_ref},Modulacion!$A$2:$A${fm_lookup_last_row},0))"
            )
            ws.cell(
                row=row_idx,
                column=col_idx,
                value=f"=({raw_ref}*({fm_formula}/{fm_po_cell}))/-1000"
            )

    ws.freeze_panes = "B2"
    autofit(ws, max_width=22)


def write_summary_sheet(
    ws,
    hours: List[int],
    z2_bars_count: int,
    z3_bars_count: int,
) -> None:
    headers = [
        "Hora",
        "energia_valorizable_zona2 [MWh]",
        "energia_valorizable_zona3 [MWh]",
        "MAi_zona2 [US$/MWh]",
        "MAi_zona3 [US$/MWh]",
        "DVCi_zona2 [US$]",
        "DVCi_zona3 [US$]",
    ]
    for col_idx, h in enumerate(headers, start=1):
        ws.cell(row=1, column=col_idx, value=h)
        style_header(ws.cell(row=1, column=col_idx))

    z2_last_col = get_column_letter(1 + z2_bars_count)
    z3_last_col = get_column_letter(1 + z3_bars_count)

    for row_idx, hora in enumerate(hours, start=2):
        ws.cell(row=row_idx, column=1, value=hora)
        ws.cell(row=row_idx, column=2, value=f"=SUM(Energia_Val_Z2_MWh!B{row_idx}:{z2_last_col}{row_idx})")
        ws.cell(row=row_idx, column=3, value=f"=SUM(Energia_Val_Z3_MWh!B{row_idx}:{z3_last_col}{row_idx})")
        ws.cell(row=row_idx, column=4, value=f"=MAi_Z2!D{row_idx}")
        ws.cell(row=row_idx, column=5, value=f"=MAi_Z3!D{row_idx}")
        ws.cell(row=row_idx, column=6, value=f"=B{row_idx}*D{row_idx}")
        ws.cell(row=row_idx, column=7, value=f"=C{row_idx}*E{row_idx}")

    ws["I2"] = "DVC_zona2 [US$]"
    ws["I3"] = "DVC_zona3 [US$]"
    ws["I4"] = "DVC_total [US$]"
    style_section_header(ws["I2"])
    style_section_header(ws["I3"])
    style_section_header(ws["I4"])

    end_row = 1 + len(hours)
    ws["J2"] = f"=SUM(F2:F{end_row})"
    ws["J3"] = f"=SUM(G2:G{end_row})"
    ws["J4"] = "=J2+J3"

    ws.freeze_panes = "A2"
    autofit(ws, max_width=24)


def build_hourly_technical_rows(
    hours: List[int],
    bars_z2: List[str],
    bars_z3: List[str],
    values_z2: Dict[Tuple[int, str], float],
    values_z3: Dict[Tuple[int, str], float],
    norm_to_fm: Dict[str, float],
    mai_z2_map: Dict[int, float],
    mai_z3_map: Dict[int, float],
    fm_po_z2: float,
    fm_po_z3: float,
) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []

    for hora in hours:
        energia_val_z2 = 0.0
        for bar in bars_z2:
            energia_raw = values_z2.get((hora, bar), 0.0)
            fmk = norm_to_fm[normalize_text(bar)]
            energia_val_z2 += (energia_raw * (fmk / fm_po_z2)) / -1000.0

        energia_val_z3 = 0.0
        for bar in bars_z3:
            energia_raw = values_z3.get((hora, bar), 0.0)
            fmk = norm_to_fm[normalize_text(bar)]
            energia_val_z3 += (energia_raw * (fmk / fm_po_z3)) / -1000.0

        mai_z2 = mai_z2_map[hora]
        mai_z3 = mai_z3_map[hora]
        dvci_z2 = energia_val_z2 * mai_z2
        dvci_z3 = energia_val_z3 * mai_z3

        rows.append({
            "Hora": hora,
            "energia_valorizable_zona2": energia_val_z2,
            "energia_valorizable_zona3": energia_val_z3,
            "MAi_zona2": mai_z2,
            "MAi_zona3": mai_z3,
            "DVCi_zona2": dvci_z2,
            "DVCi_zona3": dvci_z3,
        })

    return rows


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Genera el reporte final Excel del DVC mensual.")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--periodo", type=str, help="Periodo YYYY-MM o YYYYMM")
    g.add_argument("--yymm", type=str, help="Periodo YYMM")
    p.add_argument("--config", type=str, default=None, help="Ruta config JSON")
    p.add_argument("--log-level", type=str, default="INFO")
    return p


def main() -> None:
    args = build_arg_parser().parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    periodo_input = args.yymm.strip() if args.yymm else args.periodo.strip()
    yyyymm, yymm, _year, _month = period_ids(periodo_input)

    repo_root = find_project_root(Path(__file__).resolve().parent)
    cfg_path = Path(args.config).resolve() if args.config else (repo_root / "config" / "dvc_report_excel.json")
    cfg = load_json(cfg_path)

    paths_cfg = cfg.get("paths") or {}
    processed_dir = resolve_path(repo_root, paths_cfg.get("processed_dir", "data/processed"))
    reports_dir = resolve_path(repo_root, paths_cfg.get("reports_dir", "reports"))
    inputs_monthly_dir = resolve_path(repo_root, paths_cfg.get("inputs_monthly_dir", "inputs/monthly"))

    input_cfg = cfg.get("input") or {}
    dvc_domain_subdir = str(input_cfg.get("domain_subdir", "dvc")).strip()
    pto_compra_stage_subdir = str(input_cfg.get("pto_compra_stage_subdir", "pto_compra_1h")).strip()
    energia_z2_name = str(input_cfg.get("energia_z2_filename_template", "energia_pto_compra_1h__z2__{yyyymm}.csv")).format(yyyymm=yyyymm)
    energia_z3_name = str(input_cfg.get("energia_z3_filename_template", "energia_pto_compra_1h__z3__{yyyymm}.csv")).format(yyyymm=yyyymm)

    ma_domain_subdir = str(input_cfg.get("ma_domain_subdir", "ma")).strip()
    mai_stage_subdir = str(input_cfg.get("mai_stage_subdir", "mai")).strip()
    mai_z2_name = str(input_cfg.get("mai_z2_filename_template", "mai_1h__z2__{yyyymm}.csv")).format(yyyymm=yyyymm)
    mai_z3_name = str(input_cfg.get("mai_z3_filename_template", "mai_1h__z3__{yyyymm}.csv")).format(yyyymm=yyyymm)

    modulacion_subdir = str(input_cfg.get("modulacion_monthly_subdir", "dvc/modulacion")).strip()
    modulacion_name = str(input_cfg.get("modulacion_filename_template", "modulacion_puntos_compra__{yyyymm}.csv")).format(yyyymm=yyyymm)
    delimiter = str(input_cfg.get("delimiter", ";"))
    encoding = str(input_cfg.get("encoding", "utf-8"))

    output_cfg = cfg.get("output") or {}
    reports_domain_subdir = str(output_cfg.get("reports_domain_subdir", "dvc")).strip()
    workbook_name = str(output_cfg.get("workbook_filename_template", "DVC_Licitacion2025_02__{yyyymm}.xlsx")).format(yyyymm=yyyymm)
    manifest_name = str(output_cfg.get("manifest_filename_template", "DVC_Licitacion2025_02__{yyyymm}__manifest.json")).format(yyyymm=yyyymm)
    hourly_csv_name = str(output_cfg.get("hourly_csv_filename_template", "dvc_horario__{yyyymm}.csv")).format(yyyymm=yyyymm)
    summary_json_name = str(output_cfg.get("summary_json_filename_template", "dvc_resumen__{yyyymm}.json")).format(yyyymm=yyyymm)

    mai_z2_path = (processed_dir / yyyymm / ma_domain_subdir / mai_stage_subdir / mai_z2_name).resolve()
    mai_z3_path = (processed_dir / yyyymm / ma_domain_subdir / mai_stage_subdir / mai_z3_name).resolve()
    energia_z2_path = (processed_dir / yyyymm / dvc_domain_subdir / pto_compra_stage_subdir / energia_z2_name).resolve()
    energia_z3_path = (processed_dir / yyyymm / dvc_domain_subdir / pto_compra_stage_subdir / energia_z3_name).resolve()
    modulacion_path = (inputs_monthly_dir / yyyymm / Path(modulacion_subdir) / modulacion_name).resolve()

    out_dir = (reports_dir / reports_domain_subdir / yyyymm).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    out_xlsx = out_dir / workbook_name
    out_manifest = out_dir / manifest_name
    out_hourly_csv = out_dir / hourly_csv_name
    out_summary_json = out_dir / summary_json_name

    LOGGER.info("MAi Z2 CSV: %s", mai_z2_path)
    LOGGER.info("MAi Z3 CSV: %s", mai_z3_path)
    LOGGER.info("Energia Z2: %s", energia_z2_path)
    LOGGER.info("Energia Z3: %s", energia_z3_path)
    LOGGER.info("Modulacion: %s", modulacion_path)

    mai_z2 = load_mai_vector_from_csv(mai_z2_path, delimiter=delimiter, encoding=encoding)
    mai_z3 = load_mai_vector_from_csv(mai_z3_path, delimiter=delimiter, encoding=encoding)

    if len(mai_z2) != len(mai_z3):
        raise ValueError("Los vectores MAi Z2 y Z3 no tienen la misma cantidad de horas.")

    hours_z2, bars_z2_raw, values_z2_raw = load_energy_matrix(energia_z2_path, delimiter=delimiter, encoding=encoding)
    hours_z3, bars_z3_raw, values_z3_raw = load_energy_matrix(energia_z3_path, delimiter=delimiter, encoding=encoding)

    if hours_z2 != hours_z3:
        raise ValueError("Los archivos Z2 y Z3 no tienen el mismo vector horario.")

    hours = hours_z2
    mai_hours = [int(r["hora_correlativo"]) for r in mai_z2]
    if hours != mai_hours:
        raise ValueError(
            "Las horas del archivo energético no coinciden con las horas del MAi. "
            f"MAi: min={min(mai_hours)}, max={max(mai_hours)}, n={len(mai_hours)} | "
            f"Energía: min={min(hours)}, max={max(hours)}, n={len(hours)}"
        )

    bars_needed = sorted(set(bars_z2_raw) | set(bars_z3_raw) | {"ALTO JAHUEL 220", "CHARRUA 220"})
    modulation_rows, norm_to_fm, norm_to_display = load_modulation_table(
        modulacion_path,
        bars_needed=bars_needed,
        delimiter=delimiter,
        encoding=encoding,
    )

    bars_z2, values_z2 = canonicalize_energy_matrix(bars_z2_raw, values_z2_raw, norm_to_display)
    bars_z3, values_z3 = canonicalize_energy_matrix(bars_z3_raw, values_z3_raw, norm_to_display)

    fm_po_z2 = norm_to_fm[normalize_text("ALTO JAHUEL 220")]
    fm_po_z3 = norm_to_fm[normalize_text("CHARRUA 220")]

    mai_z2_map = {int(r["hora_correlativo"]): float(r["MAi"]) for r in mai_z2}
    mai_z3_map = {int(r["hora_correlativo"]): float(r["MAi"]) for r in mai_z3}

    hourly_rows = build_hourly_technical_rows(
        hours=hours,
        bars_z2=bars_z2,
        bars_z3=bars_z3,
        values_z2=values_z2,
        values_z3=values_z3,
        norm_to_fm=norm_to_fm,
        mai_z2_map=mai_z2_map,
        mai_z3_map=mai_z3_map,
        fm_po_z2=fm_po_z2,
        fm_po_z3=fm_po_z3,
    )

    summary_data = {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "hours": len(hours),
        "barras_z2": len(bars_z2),
        "barras_z3": len(bars_z3),
        "DVC_zona2": sum(r["DVCi_zona2"] for r in hourly_rows),
        "DVC_zona3": sum(r["DVCi_zona3"] for r in hourly_rows),
    }
    summary_data["DVC_total"] = summary_data["DVC_zona2"] + summary_data["DVC_zona3"]

    wb = Workbook()
    configure_workbook_recalc_on_open(wb)

    default_ws = wb.active
    wb.remove(default_ws)

    ws_summary = wb.create_sheet("Resumen_DVC")
    ws_mai_z2 = wb.create_sheet("MAi_Z2")
    ws_mai_z3 = wb.create_sheet("MAi_Z3")
    ws_e_pc_z2 = wb.create_sheet("Energia_PC_Z2")
    ws_e_pc_z3 = wb.create_sheet("Energia_PC_Z3")
    ws_mod = wb.create_sheet("Modulacion")
    ws_e_val_z2 = wb.create_sheet("Energia_Val_Z2_MWh")
    ws_e_val_z3 = wb.create_sheet("Energia_Val_Z3_MWh")

    write_simple_table(
        ws_mai_z2,
        ["hora_correlativo", "nombre_barra", "tension", "MAi"],
        [[r["hora_correlativo"], r["nombre_barra"], r["tension"], r["MAi"]] for r in mai_z2],
    )
    write_simple_table(
        ws_mai_z3,
        ["hora_correlativo", "nombre_barra", "tension", "MAi"],
        [[r["hora_correlativo"], r["nombre_barra"], r["tension"], r["MAi"]] for r in mai_z3],
    )

    write_transposed_energy_sheet(ws_e_pc_z2, hours, bars_z2, values_z2)
    write_transposed_energy_sheet(ws_e_pc_z3, hours, bars_z3, values_z3)

    write_modulation_sheet(ws_mod, modulation_rows, fm_po_z2, fm_po_z3)

    fm_lookup_last_row = 1 + len(modulation_rows)
    write_modulated_sheet(
        ws_e_val_z2,
        raw_sheet_name="Energia_PC_Z2",
        bars=bars_z2,
        hours=hours,
        fm_lookup_last_row=fm_lookup_last_row,
        fm_po_cell="Modulacion!$E$2",
    )
    write_modulated_sheet(
        ws_e_val_z3,
        raw_sheet_name="Energia_PC_Z3",
        bars=bars_z3,
        hours=hours,
        fm_lookup_last_row=fm_lookup_last_row,
        fm_po_cell="Modulacion!$E$3",
    )

    write_summary_sheet(ws_summary, hours, len(bars_z2), len(bars_z3))

    wb.save(out_xlsx)

    write_csv(
        out_hourly_csv,
        [
            "Hora",
            "energia_valorizable_zona2",
            "energia_valorizable_zona3",
            "MAi_zona2",
            "MAi_zona3",
            "DVCi_zona2",
            "DVCi_zona3",
        ],
        hourly_rows,
        delimiter=delimiter,
    )

    out_summary_json.write_text(
        json.dumps(summary_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "inputs": {
            "mai_z2_csv": str(mai_z2_path),
            "mai_z3_csv": str(mai_z3_path),
            "energia_z2_csv": str(energia_z2_path),
            "energia_z3_csv": str(energia_z3_path),
            "modulacion_csv": str(modulacion_path),
        },
        "outputs": {
            "workbook": str(out_xlsx),
            "hourly_csv": str(out_hourly_csv),
            "summary_json": str(out_summary_json),
        },
        "metrics": {
            "hours": len(hours),
            "barras_z2": len(bars_z2),
            "barras_z3": len(bars_z3),
            "DVC_zona2": summary_data["DVC_zona2"],
            "DVC_zona3": summary_data["DVC_zona3"],
            "DVC_total": summary_data["DVC_total"],
        },
    }
    out_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    LOGGER.info("Reporte DVC Excel OK")
    LOGGER.info("Workbook: %s", out_xlsx)
    LOGGER.info("Hourly CSV: %s", out_hourly_csv)
    LOGGER.info("Summary JSON: %s", out_summary_json)
    LOGGER.info("Manifest: %s", out_manifest)


if __name__ == "__main__":
    main()