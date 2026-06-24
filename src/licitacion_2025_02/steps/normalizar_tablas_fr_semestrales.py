#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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

OUTPUT_FIELDS = [
    "barra_retiro_fr",
    "sistema",
    "Barra_Pto_Compra",
    "fr",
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


def semester_id_from_year_month(year: int, month: int) -> str:
    if not (1 <= month <= 12):
        raise ValueError(f"Mes inválido para semestre: {month}")

    return f"{year}S1" if month <= 6 else f"{year}S2"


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


def normalize_barra(value: Any) -> str:
    return str(value).strip().upper()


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


def normalize_fr_workbook(
    workbook_path: Path,
    output_csv_path: Path,
    *,
    semester_id: str,
    delimiter: str = ";",
    summary_path: Optional[Path] = None,
    manifest_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Normaliza un workbook semestral de FR a CSV plano.

    Los FR son parámetros de referenciación y no dependen de la granularidad
    temporal del cálculo DVC. La misma tabla normalizada alimenta el flujo
    productivo 15min y puede alimentar comparaciones legacy 1h.
    """
    if not workbook_path.exists():
        raise FileNotFoundError(f"No existe workbook FR: {workbook_path}")

    wb = load_workbook(workbook_path, read_only=True, data_only=True)

    seen_barras_retiro: set[str] = set()
    rows_out: List[Dict[str, Any]] = []
    barras_duplicadas_omitidas: List[Dict[str, Any]] = []
    hojas_procesadas: List[Dict[str, Any]] = []
    hojas_faltantes: List[str] = []

    rows_by_sistema: Dict[str, int] = defaultdict(int)
    barras_by_sistema: Dict[str, set[str]] = defaultdict(set)
    fr_sum_by_barra: Dict[str, float] = defaultdict(float)
    fr_count_by_barra: Dict[str, int] = defaultdict(int)

    blank_pto_compra_headers = 0
    non_numeric_values_omitted = 0
    zero_values_omitted = 0
    empty_rows_omitted = 0

    for sheet_name, sistema in SHEET_PRIORITY:
        if sheet_name not in wb.sheetnames:
            LOGGER.warning("No existe hoja esperada en workbook FR: %s", sheet_name)
            hojas_faltantes.append(sheet_name)
            continue

        ws = wb[sheet_name]

        try:
            header = next(ws.iter_rows(min_row=1, max_row=1, values_only=True))
        except StopIteration:
            LOGGER.warning("Hoja vacía omitida: %s", sheet_name)
            hojas_procesadas.append(
                {
                    "sheet_name": sheet_name,
                    "sistema": sistema,
                    "status": "EMPTY",
                    "rows_emitted": 0,
                    "barras_retiro": 0,
                }
            )
            continue

        barras_pto_compra = [
            str(value).strip() if value is not None else ""
            for value in header[1:]
        ]

        rows_emitted_sheet = 0
        barras_retiro_sheet: set[str] = set()

        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row:
                empty_rows_omitted += 1
                continue

            barra_retiro = str(row[0]).strip() if row[0] is not None else ""
            if not barra_retiro:
                empty_rows_omitted += 1
                continue

            barra_retiro_key = normalize_barra(barra_retiro)

            if barra_retiro_key in seen_barras_retiro:
                barras_duplicadas_omitidas.append(
                    {
                        "barra_retiro_fr": barra_retiro,
                        "sheet_omitida": sheet_name,
                        "sistema_omitido": sistema,
                    }
                )
                continue

            entries_local: List[Dict[str, Any]] = []

            for idx, barra_pto_compra in enumerate(barras_pto_compra, start=1):
                if not barra_pto_compra:
                    blank_pto_compra_headers += 1
                    continue

                if idx >= len(row):
                    continue

                fr = parse_float(row[idx])

                if fr is None:
                    if row[idx] not in (None, ""):
                        non_numeric_values_omitted += 1
                    continue

                if abs(fr) < 1e-15:
                    zero_values_omitted += 1
                    continue

                entries_local.append(
                    {
                        "barra_retiro_fr": barra_retiro,
                        "sistema": sistema,
                        "Barra_Pto_Compra": barra_pto_compra,
                        "fr": f"{fr:.12f}",
                    }
                )

            if entries_local:
                seen_barras_retiro.add(barra_retiro_key)
                barras_retiro_sheet.add(barra_retiro)
                rows_out.extend(entries_local)
                rows_emitted_sheet += len(entries_local)

                for entry in entries_local:
                    rows_by_sistema[sistema] += 1
                    barras_by_sistema[sistema].add(barra_retiro)
                    fr_value = parse_float(entry["fr"]) or 0.0
                    fr_sum_by_barra[barra_retiro] += fr_value
                    fr_count_by_barra[barra_retiro] += 1

        hojas_procesadas.append(
            {
                "sheet_name": sheet_name,
                "sistema": sistema,
                "status": "OK",
                "rows_emitted": rows_emitted_sheet,
                "barras_retiro": len(barras_retiro_sheet),
            }
        )

    rows_out.sort(
        key=lambda row: (
            str(row["barra_retiro_fr"]),
            str(row["sistema"]),
            str(row["Barra_Pto_Compra"]),
        )
    )

    write_csv(
        output_csv_path,
        OUTPUT_FIELDS,
        rows_out,
        delimiter=delimiter,
    )

    fr_sums = list(fr_sum_by_barra.values())

    summary = {
        "created_at_utc": _utc_now_iso(),
        "semester_id": semester_id,
        "methodology": {
            "status": "productive_reference",
            "script_role": "normalizacion_fr_semestral",
            "parameter_granularity": "semester",
            "temporal_calculation_granularity_dependency": "none",
            "applies_to": [
                "energia_pto_compra_15min",
                "energia_pto_compra_1h_legacy",
            ],
            "note": (
                "Los FR son factores de referenciación semestrales. No cambian "
                "por la refactorización del DVC a granularidad quinceminutal."
            ),
        },
        "workbook_fr": str(workbook_path),
        "output_csv": str(output_csv_path),
        "barras_retiro_normalizadas": len(seen_barras_retiro),
        "filas_fr_emitidas": len(rows_out),
        "duplicadas_omitidas": len(barras_duplicadas_omitidas),
        "hojas_procesadas": hojas_procesadas,
        "hojas_faltantes": hojas_faltantes,
        "rows_by_sistema": dict(sorted(rows_by_sistema.items())),
        "barras_by_sistema": {
            sistema: len(barras)
            for sistema, barras in sorted(barras_by_sistema.items())
        },
        "omissions": {
            "blank_pto_compra_headers": blank_pto_compra_headers,
            "non_numeric_values_omitted": non_numeric_values_omitted,
            "zero_values_omitted": zero_values_omitted,
            "empty_rows_omitted": empty_rows_omitted,
        },
        "fr_sum_by_barra_stats": {
            "min": min(fr_sums) if fr_sums else None,
            "max": max(fr_sums) if fr_sums else None,
            "average": sum(fr_sums) / len(fr_sums) if fr_sums else None,
        },
    }

    if summary_path:
        summary_path.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "semester_id": semester_id,
        "methodology": summary["methodology"],
        "inputs": {
            "workbook_fr": str(workbook_path),
            "sheet_priority": [
                {
                    "sheet_name": sheet_name,
                    "sistema": sistema,
                }
                for sheet_name, sistema in SHEET_PRIORITY
            ],
        },
        "outputs": {
            "fr_normalized": str(output_csv_path),
            "summary": str(summary_path) if summary_path else None,
            "manifest": str(manifest_path) if manifest_path else None,
        },
        "schema": {
            "output_fields": OUTPUT_FIELDS,
        },
        "metrics": {
            "barras_retiro_normalizadas": len(seen_barras_retiro),
            "filas_fr_emitidas": len(rows_out),
            "duplicadas_omitidas": len(barras_duplicadas_omitidas),
            "hojas_faltantes": hojas_faltantes,
            "rows_by_sistema": dict(sorted(rows_by_sistema.items())),
            "barras_by_sistema": {
                sistema: len(barras)
                for sistema, barras in sorted(barras_by_sistema.items())
            },
        },
        "diagnostics": {
            "barras_duplicadas_omitidas": barras_duplicadas_omitidas,
            "omissions": summary["omissions"],
            "fr_sum_by_barra_stats": summary["fr_sum_by_barra_stats"],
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
            "Normaliza tablas FR semestrales a CSV plano. "
            "Los FR no dependen de la granularidad temporal del DVC."
        )
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--periodo", type=str, help="Periodo YYYY-MM o YYYYMM.")
    group.add_argument("--yymm", type=str, help="Periodo YYMM.")

    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Ruta config JSON. Default: <repo>/config/dvc_pto_compra.json",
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
    yyyymm, _, year, month = period_ids(periodo_input)
    semester_id = semester_id_from_year_month(year, month)

    repo_root = find_project_root(Path(__file__).resolve().parent)

    config_path = (
        Path(args.config).resolve()
        if args.config
        else (repo_root / "config" / "dvc_pto_compra.json").resolve()
    )
    cfg = load_json(config_path)
    LOGGER.info("Config cargado: %s", config_path)

    paths_cfg = cfg.get("paths") or {}
    inputs_semester_dir = resolve_path(repo_root, str(paths_cfg.get("inputs_semester_dir", "inputs/semester")))
    staging_dir = resolve_path(repo_root, str(paths_cfg.get("staging_dir", "data/staging")))

    input_cfg = cfg.get("input") or {}
    semester_dvc_subdir = str(input_cfg.get("semester_dvc_subdir", "dvc")).strip()
    delimiter = str(input_cfg.get("delimiter", ";"))

    if semester_id.endswith("S1"):
        fr_filename = input_cfg.get("fr_workbook_s1_filename")
    else:
        fr_filename = input_cfg.get("fr_workbook_s2_filename")

    if fr_filename is None or str(fr_filename).strip() == "":
        raise ValueError(f"No se configuró workbook FR para semestre {semester_id}")

    fr_path = (
        inputs_semester_dir
        / semester_id
        / semester_dvc_subdir
        / "factores_referenciacion"
        / str(fr_filename).strip()
    ).resolve()

    output_cfg = cfg.get("output") or {}
    reference_stage_subdir = str(output_cfg.get("reference_stage_subdir", "reference")).strip()

    out_csv_name = str(
        output_cfg.get("fr_normalized_filename_template", "fr_normalizados__{semester_id}.csv")
    ).format(semester_id=semester_id)
    out_summary_name = str(
        output_cfg.get("fr_normalized_summary_filename_template", "fr_normalizados__{semester_id}__resumen.json")
    ).format(semester_id=semester_id)
    out_manifest_name = str(
        output_cfg.get("fr_normalized_manifest_filename_template", "fr_normalizados__{semester_id}__manifest.json")
    ).format(semester_id=semester_id)

    out_dir = (staging_dir / yyyymm / "dvc" / reference_stage_subdir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    out_csv_path = out_dir / out_csv_name
    out_summary_path = out_dir / out_summary_name
    out_manifest_path = out_dir / out_manifest_name

    LOGGER.info("Periodo: %s", yyyymm)
    LOGGER.info("Semestre: %s", semester_id)
    LOGGER.info("Workbook FR: %s", fr_path)
    LOGGER.info("Salida FR normalizados: %s", out_csv_path)

    result = normalize_fr_workbook(
        workbook_path=fr_path,
        output_csv_path=out_csv_path,
        semester_id=semester_id,
        delimiter=delimiter,
        summary_path=out_summary_path,
        manifest_path=out_manifest_path,
    )

    summary = result["summary"]

    LOGGER.info("FR normalizados OK")
    LOGGER.info("Barras retiro normalizadas: %s", summary["barras_retiro_normalizadas"])
    LOGGER.info("Filas FR emitidas: %s", summary["filas_fr_emitidas"])
    LOGGER.info("Duplicadas omitidas: %s", summary["duplicadas_omitidas"])
    LOGGER.info("Resumen: %s", out_summary_path)
    LOGGER.info("Manifest: %s", out_manifest_path)


if __name__ == "__main__":
    main()