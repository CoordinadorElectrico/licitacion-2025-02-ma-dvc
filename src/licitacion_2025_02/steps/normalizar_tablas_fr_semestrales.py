#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

from openpyxl import load_workbook


LOGGER = logging.getLogger("fr_normalize")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")

SHEET_PRIORITY = [
    ("FR_SistemaE", "E"),
    ("FR_SistemaD", "D"),
    ("FR_SistemaC", "C"),
    ("FR_SistemaB", "B"),
    ("FR_SistemaF", "F"),
    ("FR_SistemaA", "A"),
]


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
        return f"{yyyy}{mm:02d}", f"{str(yyyy)[2:]}{mm:02d}", yyyy, mm

    m = YYYYMM_RE.match(s)
    if m:
        yyyy = int(m.group("y"))
        mm = int(m.group("m"))
        return f"{yyyy}{mm:02d}", f"{str(yyyy)[2:]}{mm:02d}", yyyy, mm

    m = YYMM_RE.match(s)
    if m:
        yyyy = 2000 + int(m.group("yy"))
        mm = int(m.group("mm"))
        return f"{yyyy}{mm:02d}", f"{str(yyyy)[2:]}{mm:02d}", yyyy, mm

    raise ValueError(f"Periodo no reconocido: {period}")


def semester_id_from_year_month(year: int, month: int) -> str:
    return f"{year}S1" if month <= 6 else f"{year}S2"


def write_csv(path: Path, fieldnames: List[str], rows: List[Dict[str, Any]], delimiter: str = ";") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=delimiter)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def normalize_fr_workbook(
    workbook_path: Path,
    output_csv_path: Path,
    *,
    summary_path: Path | None = None,
    manifest_path: Path | None = None,
    delimiter: str = ";",
) -> Dict[str, Any]:
    if not workbook_path.exists():
        raise FileNotFoundError(f"No existe workbook FR: {workbook_path}")

    wb = load_workbook(workbook_path, read_only=True, data_only=True)

    seen_barras_retiro = set()
    rows_out: List[Dict[str, Any]] = []
    barras_duplicadas_omitidas = []

    for sheet_name, sistema in SHEET_PRIORITY:
        if sheet_name not in wb.sheetnames:
            LOGGER.warning("No existe hoja esperada: %s", sheet_name)
            continue

        ws = wb[sheet_name]
        header = next(ws.iter_rows(min_row=1, max_row=1, values_only=True))
        barras_pto_compra = [str(x).strip() if x is not None else "" for x in header[1:]]

        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row:
                continue

            barra_retiro = str(row[0]).strip() if row[0] is not None else ""
            if not barra_retiro:
                continue

            if barra_retiro in seen_barras_retiro:
                barras_duplicadas_omitidas.append({
                    "barra_retiro_fr": barra_retiro,
                    "sheet_omitida": sheet_name,
                })
                continue

            entries_local = []
            for idx, barra_pto_compra in enumerate(barras_pto_compra, start=1):
                if not barra_pto_compra:
                    continue
                if idx >= len(row):
                    continue
                value = row[idx]
                if value is None or str(value).strip() == "":
                    continue
                try:
                    fr = float(value)
                except Exception:
                    continue
                if abs(fr) < 1e-15:
                    continue

                entries_local.append({
                    "barra_retiro_fr": barra_retiro,
                    "sistema": sistema,
                    "Barra_Pto_Compra": barra_pto_compra,
                    "fr": f"{fr:.12f}",
                })

            if entries_local:
                seen_barras_retiro.add(barra_retiro)
                rows_out.extend(entries_local)

    rows_out.sort(key=lambda x: (x["barra_retiro_fr"], x["Barra_Pto_Compra"]))

    write_csv(
        output_csv_path,
        ["barra_retiro_fr", "sistema", "Barra_Pto_Compra", "fr"],
        rows_out,
        delimiter=delimiter,
    )

    summary = {
        "created_at_utc": _utc_now_iso(),
        "workbook_fr": str(workbook_path),
        "barras_retiro_normalizadas": len(seen_barras_retiro),
        "filas_fr_emitidas": len(rows_out),
        "duplicadas_omitidas": len(barras_duplicadas_omitidas),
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
    p = argparse.ArgumentParser(description="Normaliza tablas FR semestrales a CSV plano.")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--periodo", type=str, help="Periodo YYYY-MM o YYYYMM")
    g.add_argument("--yymm", type=str, help="Periodo YYMM")
    p.add_argument("--config", type=str, default=None, help="Ruta config JSON.")
    p.add_argument("--log-level", type=str, default="INFO")
    return p


def main() -> None:
    args = build_arg_parser().parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    periodo_input = args.yymm.strip() if args.yymm else args.periodo.strip()
    yyyymm, _, year, month = period_ids(periodo_input)
    semester_id = semester_id_from_year_month(year, month)

    repo_root = find_project_root(Path(__file__).resolve().parent)
    cfg_path = Path(args.config).resolve() if args.config else (repo_root / "config" / "dvc_pto_compra.json")
    cfg = load_json(cfg_path)

    paths_cfg = cfg.get("paths") or {}
    inputs_semester_dir = resolve_path(repo_root, paths_cfg.get("inputs_semester_dir", "inputs/semester"))
    staging_dir = resolve_path(repo_root, paths_cfg.get("staging_dir", "data/staging"))

    input_cfg = cfg.get("input") or {}
    semester_dvc_subdir = str(input_cfg.get("semester_dvc_subdir", "dvc")).strip()
    fr_filename = (
        input_cfg.get("fr_workbook_s1_filename") if semester_id.endswith("S1")
        else input_cfg.get("fr_workbook_s2_filename")
    )
    fr_path = (
        inputs_semester_dir
        / semester_id
        / semester_dvc_subdir
        / "factores_referenciacion"
        / fr_filename
    ).resolve()

    output_cfg = cfg.get("output") or {}
    reference_stage_subdir = str(output_cfg.get("reference_stage_subdir", "reference")).strip()
    out_csv_name = str(output_cfg.get("fr_normalized_filename_template", "fr_normalizados__{semester_id}.csv")).format(semester_id=semester_id)
    out_summary_name = str(output_cfg.get("fr_normalized_summary_filename_template", "fr_normalizados__{semester_id}__resumen.json")).format(semester_id=semester_id)
    out_manifest_name = str(output_cfg.get("fr_normalized_manifest_filename_template", "fr_normalizados__{semester_id}__manifest.json")).format(semester_id=semester_id)

    out_dir = (staging_dir / yyyymm / "dvc" / reference_stage_subdir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    result = normalize_fr_workbook(
        workbook_path=fr_path,
        output_csv_path=out_dir / out_csv_name,
        summary_path=out_dir / out_summary_name,
        manifest_path=out_dir / out_manifest_name,
    )

    LOGGER.info("FR normalizados OK")
    LOGGER.info("Resumen: %s", result["summary"])


if __name__ == "__main__":
    main()