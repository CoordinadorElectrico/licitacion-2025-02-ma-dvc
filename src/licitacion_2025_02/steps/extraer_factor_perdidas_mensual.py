#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from openpyxl import load_workbook


LOGGER = logging.getLogger("perdidas_monthly")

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


def period_ids(period: str) -> tuple[str, int, int]:
    s = period.strip()

    m = PERIOD_RE.match(s)
    if m:
        yyyy = int(m.group("y"))
        mm = int(m.group("m"))
        return f"{yyyy}{mm:02d}", yyyy, mm

    m = YYYYMM_RE.match(s)
    if m:
        yyyy = int(m.group("y"))
        mm = int(m.group("m"))
        return f"{yyyy}{mm:02d}", yyyy, mm

    m = YYMM_RE.match(s)
    if m:
        yyyy = 2000 + int(m.group("yy"))
        mm = int(m.group("mm"))
        return f"{yyyy}{mm:02d}", yyyy, mm

    raise ValueError(f"Periodo no reconocido: {period}")


def parse_month_cell(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    s = str(value).strip()
    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def write_csv(path: Path, fieldnames: List[str], rows: List[Dict[str, Any]], delimiter: str = ";") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=delimiter)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def extract_perdidas_monthly(
    workbook_path: Path,
    year: int,
    month: int,
    output_csv_path: Path,
    *,
    summary_path: Path | None = None,
    manifest_path: Path | None = None,
    delimiter: str = ";",
) -> Dict[str, Any]:
    if not workbook_path.exists():
        raise FileNotFoundError(f"No existe workbook de pérdidas: {workbook_path}")

    wb = load_workbook(workbook_path, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]

    rows_out: List[Dict[str, Any]] = []

    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or len(row) < 4:
            continue

        mes_cell = parse_month_cell(row[1])  # columna B
        sistema = str(row[2]).strip() if row[2] is not None else ""  # columna C
        factor = row[3]  # columna D

        if mes_cell is None or not sistema:
            continue

        if mes_cell.year == year and mes_cell.month == month:
            rows_out.append({
                "mes": mes_cell.strftime("%Y-%m-%d"),
                "sistema": sistema,
                "factor_perdidas": f"{float(factor):.12f}",
            })

    rows_out.sort(key=lambda x: x["sistema"])

    write_csv(output_csv_path, ["mes", "sistema", "factor_perdidas"], rows_out, delimiter=delimiter)

    summary = {
        "created_at_utc": _utc_now_iso(),
        "workbook_perdidas": str(workbook_path),
        "mes": f"{year}-{month:02d}",
        "sistemas_encontrados": [row["sistema"] for row in rows_out],
        "cantidad_filas": len(rows_out),
    }

    if summary_path:
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "input": str(workbook_path),
        "output": str(output_csv_path),
    }

    if manifest_path:
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return {"summary": summary, "manifest": manifest}


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Extrae factor de pérdidas mensual.")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--periodo", type=str, help="Periodo YYYY-MM o YYYYMM")
    g.add_argument("--yymm", type=str, help="Periodo YYMM")
    p.add_argument("--config", type=str, default=None)
    p.add_argument("--log-level", type=str, default="INFO")
    return p


def main() -> None:
    args = build_arg_parser().parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    periodo_input = args.yymm.strip() if args.yymm else args.periodo.strip()
    yyyymm, year, month = period_ids(periodo_input)

    repo_root = find_project_root(Path(__file__).resolve().parent)
    cfg_path = Path(args.config).resolve() if args.config else (repo_root / "config" / "dvc_pto_compra.json")
    cfg = load_json(cfg_path)

    paths_cfg = cfg.get("paths") or {}
    inputs_annual_dir = resolve_path(repo_root, paths_cfg.get("inputs_annual_dir", "inputs/annual"))
    staging_dir = resolve_path(repo_root, paths_cfg.get("staging_dir", "data/staging"))

    input_cfg = cfg.get("input") or {}
    annual_dvc_subdir = str(input_cfg.get("annual_dvc_subdir", "dvc")).strip()
    perdidas_filename = str(input_cfg.get("perdidas_workbook_filename_template", "{year}-ART-Perdidas Zonales.xlsx")).format(year=year)

    workbook_path = (
        inputs_annual_dir
        / str(year)
        / annual_dvc_subdir
        / "perdidas_zonales"
        / perdidas_filename
    ).resolve()

    output_cfg = cfg.get("output") or {}
    reference_stage_subdir = str(output_cfg.get("reference_stage_subdir", "reference")).strip()
    out_csv_name = str(output_cfg.get("perdidas_filename_template", "factores_perdidas__{yyyymm}.csv")).format(yyyymm=yyyymm)
    out_summary_name = str(output_cfg.get("perdidas_summary_filename_template", "factores_perdidas__{yyyymm}__resumen.json")).format(yyyymm=yyyymm)
    out_manifest_name = str(output_cfg.get("perdidas_manifest_filename_template", "factores_perdidas__{yyyymm}__manifest.json")).format(yyyymm=yyyymm)

    out_dir = (staging_dir / yyyymm / "dvc" / reference_stage_subdir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    result = extract_perdidas_monthly(
        workbook_path=workbook_path,
        year=year,
        month=month,
        output_csv_path=out_dir / out_csv_name,
        summary_path=out_dir / out_summary_name,
        manifest_path=out_dir / out_manifest_name,
    )

    LOGGER.info("Pérdidas mensuales OK")
    LOGGER.info("Resumen: %s", result["summary"])


if __name__ == "__main__":
    main()