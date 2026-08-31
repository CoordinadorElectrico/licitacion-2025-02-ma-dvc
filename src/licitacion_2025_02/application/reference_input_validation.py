"""Preflight semántico de workbooks FR y pérdidas antes de cálculos voluminosos."""

from __future__ import annotations

import csv
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from ..domain.period import Period, parse_period
from .monthly_workflow import MonthlyWorkflowBuilder
from .project_configuration import ProjectConfiguration

FR_SHEET_SYSTEMS: tuple[tuple[str, str], ...] = (
    ("FR_SistemaE", "E"),
    ("FR_SistemaD", "D"),
    ("FR_SistemaC", "C"),
    ("FR_SistemaB", "B"),
    ("FR_SistemaF", "F"),
    ("FR_SistemaA", "A"),
)
EXPECTED_LOSS_SYSTEMS = frozenset({"A", "B", "C", "D", "E", "F"})


@dataclass(frozen=True, slots=True)
class FrSheetLayout:
    header_row: int
    withdrawal_column: int
    purchase_columns: tuple[tuple[int, str], ...]


def _normalized_text(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(character for character in text if not unicodedata.combining(character))
    text = re.sub(r"\s+", " ", text).strip().upper()
    return text


def _normalized_tension(value: object) -> str:
    text = str(value or "").strip().replace(",", ".")
    if not text:
        return ""
    try:
        number = float(text)
    except ValueError:
        return _normalized_text(text)
    return str(int(number)) if number.is_integer() else str(number)


def _number(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", ".")
    if not text or text.startswith("="):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _date_value(value: object) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    for pattern in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d.%m.%Y"):
        try:
            return datetime.strptime(text[:10], pattern).date()
        except ValueError:
            continue
    return None


def detect_fr_sheet_layout(worksheet: Any) -> FrSheetLayout:
    """Detecta encabezado y columnas sin asumir fila 1 ni columna A."""

    max_row = min(int(getattr(worksheet, "max_row", 0) or 0), 12)
    max_column = int(getattr(worksheet, "max_column", 0) or 0)
    for row_number in range(1, max_row + 1):
        values = next(
            worksheet.iter_rows(
                min_row=row_number,
                max_row=row_number,
                max_col=max_column,
                values_only=True,
            )
        )
        for column, raw_value in enumerate(values):
            label = _normalized_text(raw_value)
            if "PUNTO DE RETIRO" not in label or "NUDO NACIONAL" not in label:
                continue
            purchase_columns: list[tuple[int, str]] = []
            for purchase_column in range(column + 1, len(values)):
                raw_header = values[purchase_column]
                header = str(raw_header).strip() if raw_header is not None else ""
                normalized = _normalized_text(header)
                if not header or any(token in normalized for token in ("TOTAL", "SUMA", "CONTROL")):
                    continue
                purchase_columns.append((purchase_column, header))
            if not purchase_columns:
                raise ValueError(
                    f"[FR_LAYOUT_INVALID] {worksheet.title}: se detectó el encabezado "
                    "de retiros, pero no existen puntos de compra a su derecha."
                )
            return FrSheetLayout(
                header_row=row_number,
                withdrawal_column=column,
                purchase_columns=tuple(purchase_columns),
            )
    raise ValueError(
        f"[FR_LAYOUT_INVALID] {worksheet.title}: no se encontró el encabezado "
        "'Punto de Retiro/Nudo Nacional' en las primeras 12 filas."
    )


def inspect_fr_workbook(path: Path) -> dict[str, object]:
    errors: list[str] = []
    sheets: list[dict[str, object]] = []
    routes: dict[str, dict[str, object]] = {}
    seen_route_bars: set[str] = set()
    if not path.is_file():
        return {
            "status": "FAIL",
            "path": path.as_posix(),
            "errors": [f"[FR_FILE_MISSING] No existe el workbook FR: {path}"],
            "sheets": sheets,
            "routes": routes,
        }

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet_name, system in FR_SHEET_SYSTEMS:
            if sheet_name not in workbook.sheetnames:
                errors.append(f"[FR_SHEET_MISSING] Falta la hoja {sheet_name}.")
                continue
            worksheet: Any = workbook[sheet_name]
            try:
                layout = detect_fr_sheet_layout(worksheet)
            except ValueError as exc:
                errors.append(str(exc))
                continue
            bars: set[str] = set()
            emitted = 0
            for row in worksheet.iter_rows(
                min_row=layout.header_row + 1,
                values_only=True,
            ):
                if layout.withdrawal_column >= len(row):
                    continue
                raw_bar = row[layout.withdrawal_column]
                bar = str(raw_bar).strip() if raw_bar is not None else ""
                if not bar:
                    continue
                route_points: set[str] = set()
                for column, purchase_point in layout.purchase_columns:
                    if column >= len(row):
                        continue
                    value = _number(row[column])
                    if value is not None and abs(value) >= 1e-15:
                        route_points.add(purchase_point)
                if route_points:
                    bars.add(bar)
                    emitted += len(route_points)
                    route_key = _normalized_text(bar)
                    if route_key not in seen_route_bars:
                        seen_route_bars.add(route_key)
                        routes[route_key] = {
                            "bar": bar,
                            "system": system,
                            "purchase_points": sorted(route_points),
                        }
            if not bars or emitted == 0:
                errors.append(
                    f"[FR_SHEET_EMPTY] {sheet_name} no contiene factores numéricos utilizables."
                )
            sheets.append(
                {
                    "sheet_name": sheet_name,
                    "system": system,
                    "header_row": layout.header_row,
                    "withdrawal_column": layout.withdrawal_column + 1,
                    "purchase_points": len(layout.purchase_columns),
                    "withdrawal_bars": len(bars),
                    "factor_rows": emitted,
                }
            )
    finally:
        workbook.close()

    return {
        "status": "PASS" if not errors else "FAIL",
        "path": path.as_posix(),
        "errors": errors,
        "sheets": sheets,
        "routes": routes,
    }


def _csv_mapping(path: Path) -> tuple[dict[str, str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", errors="strict", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=";")
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado CSV: {path}")
        headers = {
            _normalized_text(header).replace(" ", "_"): header for header in reader.fieldnames
        }
        rows = [
            {
                normalized: str(raw.get(original) or "").strip()
                for normalized, original in headers.items()
            }
            for raw in reader
        ]
    return headers, rows


def inspect_semester_catalogs(
    dictionary_path: Path,
    purchase_points_path: Path,
    fr_report: dict[str, object],
) -> dict[str, object]:
    errors: list[str] = []
    dictionary_rows = 0
    purchase_points: set[str] = set()
    missing_fr_bars: set[str] = set()
    invalid_route_points: dict[str, list[str]] = {}
    conflicting_keys: set[str] = set()

    routes_value = fr_report.get("routes")
    routes = routes_value if isinstance(routes_value, dict) else {}

    if not dictionary_path.is_file():
        errors.append(
            f"[WITHDRAWAL_DICTIONARY_MISSING] No existe el diccionario: {dictionary_path}"
        )
        dictionary_rows_raw: list[dict[str, str]] = []
    else:
        headers, dictionary_rows_raw = _csv_mapping(dictionary_path)
        required = {"NOMBRE_BARRA", "TENSION", "BARRA_FR"}
        missing = sorted(required - set(headers))
        if missing:
            errors.append("[WITHDRAWAL_DICTIONARY_COLUMNS] Faltan columnas: " + ", ".join(missing))

    if not purchase_points_path.is_file():
        errors.append(f"[PURCHASE_POINTS_MISSING] No existe el catálogo: {purchase_points_path}")
    else:
        headers, purchase_rows = _csv_mapping(purchase_points_path)
        if "BARRA_PTO_COMPRA" not in headers:
            errors.append("[PURCHASE_POINTS_COLUMNS] Falta la columna Barra_Pto_Compra.")
        else:
            purchase_points = {
                _normalized_text(row.get("BARRA_PTO_COMPRA", ""))
                for row in purchase_rows
                if row.get("BARRA_PTO_COMPRA", "").strip()
            }
            if not purchase_points:
                errors.append("[PURCHASE_POINTS_EMPTY] El catálogo no contiene barras.")

    mapping_by_key: dict[tuple[str, str], str] = {}
    for row in dictionary_rows_raw:
        source_bar = _normalized_text(row.get("NOMBRE_BARRA", ""))
        tension = _normalized_tension(row.get("TENSION", ""))
        fr_bar_raw = row.get("BARRA_FR", "").strip()
        fr_bar = _normalized_text(fr_bar_raw)
        if not source_bar or not tension or not fr_bar:
            continue
        dictionary_rows += 1
        key = (source_bar, tension)
        previous = mapping_by_key.get(key)
        if previous is not None and previous != fr_bar:
            conflicting_keys.add(f"{source_bar} {tension}")
        mapping_by_key[key] = fr_bar

        route_value = routes.get(fr_bar)
        if not isinstance(route_value, dict):
            missing_fr_bars.add(fr_bar_raw)
            continue
        points_value = route_value.get("purchase_points")
        route_points = (
            {
                _normalized_text(point)
                for point in points_value
                if isinstance(point, str) and point.strip()
            }
            if isinstance(points_value, list)
            else set()
        )
        invalid = sorted(route_points - purchase_points)
        if invalid:
            invalid_route_points[fr_bar_raw] = invalid

    if dictionary_rows == 0:
        errors.append(
            "[WITHDRAWAL_DICTIONARY_EMPTY] El diccionario no contiene mapeos utilizables."
        )
    if conflicting_keys:
        errors.append(
            "[WITHDRAWAL_DICTIONARY_CONFLICT] Llaves con más de una barra FR: "
            + ", ".join(sorted(conflicting_keys)[:20])
        )
    if missing_fr_bars:
        errors.append(
            "[WITHDRAWAL_FR_MISSING] Barras del diccionario sin tabla FR en el semestre: "
            + ", ".join(sorted(missing_fr_bars)[:30])
        )
    if invalid_route_points:
        samples = [
            f"{bar} -> {', '.join(points)}"
            for bar, points in sorted(invalid_route_points.items())[:20]
        ]
        errors.append(
            "[FR_PURCHASE_POINT_OUTSIDE_CATALOG] Rutas FR fuera del catálogo semestral: "
            + " | ".join(samples)
        )

    return {
        "status": "PASS" if not errors else "FAIL",
        "dictionary_path": dictionary_path.as_posix(),
        "purchase_points_path": purchase_points_path.as_posix(),
        "dictionary_rows": dictionary_rows,
        "purchase_points": len(purchase_points),
        "missing_fr_bars": sorted(missing_fr_bars),
        "invalid_route_points": invalid_route_points,
        "conflicting_keys": sorted(conflicting_keys),
        "errors": errors,
    }


def inspect_losses_workbook(path: Path, year: int, month: int) -> dict[str, object]:
    errors: list[str] = []
    available_periods: set[str] = set()
    target_systems: list[str] = []
    if not path.is_file():
        return {
            "status": "FAIL",
            "path": path.as_posix(),
            "period": f"{year}-{month:02d}",
            "available_periods": [],
            "systems": [],
            "errors": [f"[LOSSES_FILE_MISSING] No existe el workbook de pérdidas: {path}"],
        }

    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        if not workbook.sheetnames:
            errors.append("[LOSSES_WORKBOOK_EMPTY] El workbook de pérdidas no contiene hojas.")
        else:
            worksheet: Any = workbook[workbook.sheetnames[0]]
            for row in worksheet.iter_rows(min_row=2, values_only=True):
                if not row or len(row) < 4:
                    continue
                observed_date = _date_value(row[1])
                if observed_date is None:
                    continue
                available_periods.add(f"{observed_date.year}-{observed_date.month:02d}")
                if observed_date.year != year or observed_date.month != month:
                    continue
                system = str(row[2]).strip().upper() if row[2] is not None else ""
                factor = _number(row[3])
                if system and factor is not None and factor > 0:
                    target_systems.append(system)
    finally:
        workbook.close()

    target = f"{year}-{month:02d}"
    if not target_systems:
        available = ", ".join(sorted(available_periods)) or "ninguno"
        errors.append(
            f"[LOSSES_MONTH_MISSING] El workbook no contiene factores de pérdidas "
            f"utilizables para {target}. Períodos disponibles: {available}."
        )
    else:
        duplicates = sorted(
            {system for system in target_systems if target_systems.count(system) > 1}
        )
        if duplicates:
            errors.append(
                "[LOSSES_SYSTEM_DUPLICATED] Sistemas duplicados para "
                f"{target}: {', '.join(duplicates)}."
            )
        missing_systems = sorted(EXPECTED_LOSS_SYSTEMS - set(target_systems))
        if missing_systems:
            errors.append(
                "[LOSSES_SYSTEM_MISSING] Sistemas sin factor para "
                f"{target}: {', '.join(missing_systems)}."
            )

    return {
        "status": "PASS" if not errors else "FAIL",
        "path": path.as_posix(),
        "period": target,
        "available_periods": sorted(available_periods),
        "systems": sorted(set(target_systems)),
        "errors": errors,
    }


def validate_reference_inputs(
    project: ProjectConfiguration,
    period: str | Period,
) -> dict[str, object]:
    parsed = period if isinstance(period, Period) else parse_period(period)
    paths = MonthlyWorkflowBuilder(project, parsed).paths
    fr = inspect_fr_workbook(paths.fr_workbook)
    catalogs = inspect_semester_catalogs(
        paths.withdrawal_bar_dictionary,
        paths.purchase_points,
        fr,
    )
    losses = inspect_losses_workbook(paths.losses_workbook, parsed.year, parsed.month)
    errors: list[str] = []
    for report in (fr, catalogs, losses):
        raw_errors = report.get("errors")
        if isinstance(raw_errors, list):
            errors.extend(str(error) for error in raw_errors if isinstance(error, str))
    return {
        "schema_version": "1.0.0",
        "status": "PASS" if not errors else "FAIL",
        "period": parsed.yyyymm,
        "fr": fr,
        "catalogs": catalogs,
        "losses": losses,
        "errors": errors,
    }


def assert_reference_inputs_ready(
    project: ProjectConfiguration,
    period: str | Period,
) -> dict[str, object]:
    report = validate_reference_inputs(project, period)
    if report["status"] == "PASS":
        return report
    errors = report.get("errors")
    details = "\n".join(f"- {item}" for item in errors) if isinstance(errors, list) else ""
    raise ValueError(
        "[REFERENCE_INPUT_INVALID] Preflight semántico bloqueado para "
        f"{report['period']}.\n{details}\n"
        "Acción: reemplace el insumo oficial incompleto o incompatible y ejecute "
        "nuevamente el preflight antes de calcular."
    )


__all__ = [
    "FR_SHEET_SYSTEMS",
    "FrSheetLayout",
    "assert_reference_inputs_ready",
    "detect_fr_sheet_layout",
    "inspect_fr_workbook",
    "inspect_losses_workbook",
    "inspect_semester_catalogs",
    "validate_reference_inputs",
]
