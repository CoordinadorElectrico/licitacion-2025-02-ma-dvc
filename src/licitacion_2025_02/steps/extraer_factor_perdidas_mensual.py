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
from typing import Any, Dict, List, Optional, Tuple

from openpyxl import load_workbook


LOGGER = logging.getLogger("perdidas_monthly")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")

OUTPUT_FIELDS = [
    "mes",
    "sistema",
    "factor_perdidas",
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
    """
    Devuelve:
      - yyyymm
      - yymm
      - year
      - month
    """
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


def parse_month_cell(value: Any) -> Optional[date]:
    if value is None:
        return None

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    text = str(value).strip()
    if text == "":
        return None

    formats = [
        "%d-%m-%Y",
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%Y/%m/%d",
        "%d.%m.%Y",
    ]

    for fmt in formats:
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue

    return None


def parse_float(value: Any) -> Optional[float]:
    if value is None:
        return None

    if isinstance(value, (int, float)):
        return float(value)

    text = str(value).strip()
    if text == "":
        return None

    text = text.replace(" ", "")

    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(",", ".")

    try:
        return float(text)
    except ValueError:
        return None


def write_csv(
    path: Path,
    fieldnames: List[str],
    rows: List[Dict[str, Any]],
    delimiter: str = ";",
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames, delimiter=delimiter)
        writer.writeheader()

        for row in rows:
            writer.writerow(row)


def extract_perdidas_monthly(
    workbook_path: Path,
    year: int,
    month: int,
    output_csv_path: Path,
    *,
    yyyymm: str,
    yymm: str,
    delimiter: str = ";",
    summary_path: Optional[Path] = None,
    manifest_path: Optional[Path] = None,
    config_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Extrae factores de pérdidas zonales para un mes específico.

    Este paso no depende de la granularidad temporal del cálculo DVC. El factor
    mensual resultante se aplica posteriormente a cada intervalo 15min en el
    flujo productivo nuevo, o a salidas 1h solo en comparaciones legacy.
    """
    if not workbook_path.exists():
        raise FileNotFoundError(f"No existe workbook de pérdidas: {workbook_path}")

    wb = load_workbook(workbook_path, read_only=True, data_only=True)

    if not wb.sheetnames:
        raise ValueError(f"El workbook de pérdidas no contiene hojas: {workbook_path}")

    sheet_name = wb.sheetnames[0]
    ws = wb[sheet_name]

    rows_out: List[Dict[str, Any]] = []
    diagnostics: List[Dict[str, Any]] = []

    rows_read = 0
    rows_with_valid_month = 0
    rows_matching_month = 0
    rows_skipped_empty = 0
    rows_skipped_invalid_month = 0
    rows_skipped_invalid_factor = 0
    rows_skipped_without_system = 0

    for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        rows_read += 1

        if not row or len(row) < 4:
            rows_skipped_empty += 1
            continue

        mes_cell = parse_month_cell(row[1])  # columna B
        sistema = str(row[2]).strip() if row[2] is not None else ""  # columna C
        factor = parse_float(row[3])  # columna D

        if mes_cell is None:
            rows_skipped_invalid_month += 1
            diagnostics.append(
                {
                    "row": row_idx,
                    "motivo": "mes_invalido",
                    "mes_raw": "" if row[1] is None else str(row[1]),
                    "sistema": sistema,
                    "factor_raw": "" if row[3] is None else str(row[3]),
                }
            )
            continue

        rows_with_valid_month += 1

        if mes_cell.year != year or mes_cell.month != month:
            continue

        rows_matching_month += 1

        if not sistema:
            rows_skipped_without_system += 1
            diagnostics.append(
                {
                    "row": row_idx,
                    "motivo": "sistema_vacio",
                    "mes_raw": mes_cell.strftime("%Y-%m-%d"),
                    "sistema": sistema,
                    "factor_raw": "" if row[3] is None else str(row[3]),
                }
            )
            continue

        if factor is None:
            rows_skipped_invalid_factor += 1
            diagnostics.append(
                {
                    "row": row_idx,
                    "motivo": "factor_perdidas_invalido",
                    "mes_raw": mes_cell.strftime("%Y-%m-%d"),
                    "sistema": sistema,
                    "factor_raw": "" if row[3] is None else str(row[3]),
                }
            )
            continue

        rows_out.append(
            {
                "mes": mes_cell.strftime("%Y-%m-%d"),
                "sistema": sistema,
                "factor_perdidas": f"{factor:.12f}",
            }
        )

    rows_out.sort(key=lambda item: str(item["sistema"]))

    sistemas = [row["sistema"] for row in rows_out]
    duplicated_systems = sorted({sistema for sistema in sistemas if sistemas.count(sistema) > 1})

    if duplicated_systems:
        LOGGER.warning(
            "Se detectaron sistemas duplicados en factores de pérdidas para %s: %s",
            yyyymm,
            ", ".join(duplicated_systems),
        )

    write_csv(
        output_csv_path,
        OUTPUT_FIELDS,
        rows_out,
        delimiter=delimiter,
    )

    factor_values = [
        float(row["factor_perdidas"])
        for row in rows_out
    ]

    summary = {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "yymm": yymm,
        "month": f"{year}-{month:02d}",
        "methodology": {
            "status": "productive_parameter",
            "script_role": "extraccion_factor_perdidas_mensual",
            "parameter_granularity": "month",
            "temporal_calculation_granularity_dependency": "none",
            "applies_to": [
                "energia_pto_compra_15min",
                "energia_pto_compra_1h_legacy",
            ],
            "note": (
                "El factor de pérdidas mensual no cambia por la refactorización "
                "a granularidad quinceminutal. En el flujo productivo nuevo se "
                "aplica a cada intervalo 15min."
            ),
        },
        "workbook_perdidas": str(workbook_path),
        "sheet_name": sheet_name,
        "output_csv": str(output_csv_path),
        "sistemas_encontrados": sistemas,
        "sistemas_duplicados": duplicated_systems,
        "cantidad_filas": len(rows_out),
        "factor_min": min(factor_values) if factor_values else None,
        "factor_max": max(factor_values) if factor_values else None,
        "factor_promedio_simple": sum(factor_values) / len(factor_values) if factor_values else None,
        "diagnostics_count": len(diagnostics),
        "metrics": {
            "rows_read": rows_read,
            "rows_with_valid_month": rows_with_valid_month,
            "rows_matching_month": rows_matching_month,
            "rows_emitted": len(rows_out),
            "rows_skipped_empty": rows_skipped_empty,
            "rows_skipped_invalid_month": rows_skipped_invalid_month,
            "rows_skipped_invalid_factor": rows_skipped_invalid_factor,
            "rows_skipped_without_system": rows_skipped_without_system,
        },
    }

    if summary_path:
        summary_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "yyyymm": yyyymm,
        "yymm": yymm,
        "methodology": summary["methodology"],
        "inputs": {
            "config": str(config_path) if config_path else None,
            "workbook_perdidas": str(workbook_path),
            "sheet_name": sheet_name,
        },
        "outputs": {
            "factores_perdidas": str(output_csv_path),
            "summary": str(summary_path) if summary_path else None,
            "manifest": str(manifest_path) if manifest_path else None,
        },
        "schema": {
            "output_fields": OUTPUT_FIELDS,
            "source_columns_used": {
                "mes": "B",
                "sistema": "C",
                "factor_perdidas": "D",
            },
        },
        "metrics": summary["metrics"],
        "diagnostics": {
            "sistemas_duplicados": duplicated_systems,
            "diagnostics_count": len(diagnostics),
            "diagnostics_sample": diagnostics[:50],
        },
    }

    if manifest_path:
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    return {
        "summary": summary,
        "manifest": manifest,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Extrae factor de pérdidas mensual. "
            "El factor mensual no depende de la granularidad temporal del DVC."
        )
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--periodo", type=str, help="Periodo YYYY-MM o YYYYMM.")
    group.add_argument("--yymm", type=str, help="Periodo YYMM.")

    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Ruta config JSON. Default: <repo>/config/dvc_pto_compra.json.",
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

    config_path = (
        Path(args.config).resolve()
        if args.config
        else (repo_root / "config" / "dvc_pto_compra.json").resolve()
    )
    cfg = load_json(config_path)
    LOGGER.info("Config cargado: %s", config_path)

    paths_cfg = cfg.get("paths") or {}
    inputs_annual_dir = resolve_path(repo_root, str(paths_cfg.get("inputs_annual_dir", "inputs/annual")))
    staging_dir = resolve_path(repo_root, str(paths_cfg.get("staging_dir", "data/staging")))

    input_cfg = cfg.get("input") or {}
    annual_dvc_subdir = str(input_cfg.get("annual_dvc_subdir", "dvc")).strip()
    perdidas_filename = str(
        input_cfg.get("perdidas_workbook_filename_template", "{year}-ART-Perdidas Zonales.xlsx")
    ).format(year=year)

    workbook_path = (
        inputs_annual_dir
        / str(year)
        / annual_dvc_subdir
        / "perdidas_zonales"
        / perdidas_filename
    ).resolve()

    output_cfg = cfg.get("output") or {}
    reference_stage_subdir = str(output_cfg.get("reference_stage_subdir", "reference")).strip()

    out_csv_name = str(
        output_cfg.get("perdidas_filename_template", "factores_perdidas__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    out_summary_name = str(
        output_cfg.get("perdidas_summary_filename_template", "factores_perdidas__{yyyymm}__resumen.json")
    ).format(yyyymm=yyyymm)
    out_manifest_name = str(
        output_cfg.get("perdidas_manifest_filename_template", "factores_perdidas__{yyyymm}__manifest.json")
    ).format(yyyymm=yyyymm)

    out_dir = (staging_dir / yyyymm / "dvc" / reference_stage_subdir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    out_csv_path = out_dir / out_csv_name
    out_summary_path = out_dir / out_summary_name
    out_manifest_path = out_dir / out_manifest_name

    LOGGER.info("Periodo: %s", yyyymm)
    LOGGER.info("Workbook pérdidas: %s", workbook_path)
    LOGGER.info("Salida factores pérdidas: %s", out_csv_path)

    result = extract_perdidas_monthly(
        workbook_path=workbook_path,
        year=year,
        month=month,
        output_csv_path=out_csv_path,
        yyyymm=yyyymm,
        yymm=yymm,
        delimiter=str(input_cfg.get("delimiter", ";")),
        summary_path=out_summary_path,
        manifest_path=out_manifest_path,
        config_path=config_path,
    )

    summary = result["summary"]

    LOGGER.info("Pérdidas mensuales OK")
    LOGGER.info("Sistemas encontrados: %s", ", ".join(summary["sistemas_encontrados"]))
    LOGGER.info("Cantidad filas: %s", summary["cantidad_filas"])
    LOGGER.info("Resumen: %s", out_summary_path)
    LOGGER.info("Manifest: %s", out_manifest_path)

    if summary["sistemas_duplicados"]:
        LOGGER.warning("Sistemas duplicados: %s", ", ".join(summary["sistemas_duplicados"]))


if __name__ == "__main__":
    main()