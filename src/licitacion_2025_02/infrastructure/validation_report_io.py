"""Persistencia atómica y portable de informes formales de validación."""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from openpyxl import Workbook
from openpyxl.styles import Font

from ..domain.validation import ValidationReport


def _portable(path: Path, root: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(root.resolve()).as_posix()
    except ValueError as exc:
        raise ValueError(f"La salida {resolved} no pertenece al root portable {root}.") from exc


def _atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        "w",
        encoding="utf-8",
        newline="\n",
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    ) as handle:
        temporary = Path(handle.name)
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _write_csv(path: Path, report: ValidationReport) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(
        "w",
        encoding="utf-8-sig",
        newline="",
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    ) as handle:
        temporary = Path(handle.name)
        writer = csv.writer(handle, delimiter=";")
        writer.writerow(
            [
                "report_id",
                "run_id",
                "period",
                "status",
                "category",
                "check_id",
                "check_status",
                "title",
                "message",
                "tolerance",
                "duration_seconds",
                "source_files",
                "observed_json",
                "expected_json",
            ]
        )
        for check in report.checks:
            writer.writerow(
                [
                    report.report_id,
                    report.run_id or "",
                    report.period,
                    report.status.value,
                    check.category.value,
                    check.check_id,
                    check.status.value,
                    check.title,
                    check.message,
                    check.tolerance or "",
                    f"{check.duration_seconds:.6f}",
                    "|".join(check.source_files),
                    json.dumps(check.observed, ensure_ascii=False, sort_keys=True),
                    json.dumps(check.expected, ensure_ascii=False, sort_keys=True),
                ]
            )
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _write_xlsx(path: Path, report: ValidationReport) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    summary = workbook.active
    if summary is None:
        raise RuntimeError("Workbook sin hoja activa para el resumen de validacion.")
    summary.title = "Resumen"
    summary.append(["Campo", "Valor"])
    summary["A1"].font = Font(bold=True)
    summary["B1"].font = Font(bold=True)
    for key, value in (
        ("report_id", report.report_id),
        ("run_id", report.run_id or ""),
        ("contract_id", report.contract_id),
        ("tender_id", report.tender_id),
        ("period", report.period),
        ("status", report.status.value),
        ("policy_id", report.policy_id),
        ("policy_sha256", report.policy_sha256),
        ("engine_version", report.engine_version),
        ("artifact_set_sha256", report.artifact_set_sha256),
        ("duration_seconds", report.duration_seconds),
        ("rows_scanned", report.rows_scanned),
        ("rows_per_second", report.rows_per_second or ""),
        ("checks_total", report.summary.total),
        ("failed", report.summary.failed),
        ("warnings", report.summary.warnings),
        ("publishable", report.publishable),
    ):
        summary.append([key, value])

    checks_sheet = workbook.create_sheet("Controles")
    headers = [
        "category",
        "check_id",
        "status",
        "title",
        "message",
        "tolerance",
        "duration_seconds",
        "source_files",
        "observed_json",
        "expected_json",
    ]
    checks_sheet.append(headers)
    for cell in checks_sheet[1]:
        cell.font = Font(bold=True)
    for check in report.checks:
        checks_sheet.append(
            [
                check.category.value,
                check.check_id,
                check.status.value,
                check.title,
                check.message,
                check.tolerance or "",
                check.duration_seconds,
                "|".join(check.source_files),
                json.dumps(check.observed, ensure_ascii=False, sort_keys=True),
                json.dumps(check.expected, ensure_ascii=False, sort_keys=True),
            ]
        )
    for sheet in workbook.worksheets:
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions

    with NamedTemporaryFile(
        "wb",
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".tmp",
        delete=False,
    ) as handle:
        temporary = Path(handle.name)
    workbook.save(temporary)
    os.replace(temporary, path)


def write_validation_report(
    report: ValidationReport,
    output_dir: Path,
    *,
    portable_root: Path,
) -> ValidationReport:
    """Escribe JSON, CSV y XLSX y devuelve el informe con rutas portables."""

    resolved = output_dir.resolve()
    json_path = resolved / "validation_report.json"
    csv_path = resolved / "validation_report.csv"
    xlsx_path = resolved / "validation_report.xlsx"
    output_files = {
        "json": _portable(json_path, portable_root),
        "csv": _portable(csv_path, portable_root),
        "xlsx": _portable(xlsx_path, portable_root),
    }
    final_report = report.model_copy(update={"output_files": output_files})
    _atomic_text(
        json_path,
        json.dumps(
            final_report.model_dump(mode="json"),
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        + "\n",
    )
    _write_csv(csv_path, final_report)
    _write_xlsx(xlsx_path, final_report)
    return final_report


__all__ = ["write_validation_report"]
