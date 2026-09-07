"""Gate estructural y visual del workbook oficial listo para publicación."""

from __future__ import annotations

import json
import posixpath
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from openpyxl import load_workbook

from ...domain.errors import DataContractError
from .official_workbook import (
    CODE_NORMALIZATION_SHEET,
    CONTRACT_BLOCK_SHEET,
    CONTRACT_SUMMARY_SHEET,
    DISTRIBUTOR_SUMMARY_SHEET,
    MA_SHEET_BY_ZONE,
)
from .workbook_style import (
    DVC_NUMBER_FORMAT,
    ENERGY_NUMBER_FORMAT,
    HOURS_NUMBER_FORMAT,
    OFFICIAL_ZOOM,
    PRICE_NUMBER_FORMAT,
)

_MAIN_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL_DOC_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_REL_PKG_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_DRAWING_NS = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
_CHART_NS = "http://schemas.openxmlformats.org/drawingml/2006/chart"


@dataclass(frozen=True, slots=True)
class WorkbookCheck:
    check_id: str
    status: str
    observed: object
    expected: object
    message: str

    def to_dict(self) -> dict[str, object]:
        return {
            "check_id": self.check_id,
            "status": self.status,
            "observed": self.observed,
            "expected": self.expected,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True)
class OfficialWorkbookValidation:
    workbook: str
    status: str
    manual_edit_required: bool
    checks: tuple[WorkbookCheck, ...]

    @property
    def passed(self) -> bool:
        return self.status == "PASS"

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": "1.0.0",
            "workbook": self.workbook,
            "status": self.status,
            "manual_edit_required": self.manual_edit_required,
            "checks": [check.to_dict() for check in self.checks],
        }

    def write_json(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return path


def _check(
    checks: list[WorkbookCheck],
    check_id: str,
    passed: bool,
    observed: object,
    expected: object,
    message: str,
) -> None:
    checks.append(
        WorkbookCheck(
            check_id=check_id,
            status="PASS" if passed else "FAIL",
            observed=observed,
            expected=expected,
            message=message,
        )
    )


def _workbook_sheet_targets(archive: zipfile.ZipFile) -> dict[str, str]:
    # XML interno del XLSX generado por la aplicación; no acepta XML externo.
    workbook = ET.fromstring(archive.read("xl/workbook.xml"))  # noqa: S314
    relationships = ET.fromstring(  # noqa: S314
        archive.read("xl/_rels/workbook.xml.rels")
    )
    targets = {
        relation.attrib["Id"]: relation.attrib["Target"]
        for relation in relationships.findall(f"{{{_REL_PKG_NS}}}Relationship")
    }
    output: dict[str, str] = {}
    sheets = workbook.find(f"{{{_MAIN_NS}}}sheets")
    if sheets is None:
        return output
    for sheet in sheets:
        relationship_id = sheet.attrib[f"{{{_REL_DOC_NS}}}id"]
        target = targets[relationship_id].lstrip("/")
        if not target.startswith("xl/"):
            target = f"xl/{target}"
        output[sheet.attrib["name"]] = posixpath.normpath(target)
    return output


def _sheet_metadata(
    archive: zipfile.ZipFile,
    target: str,
    *,
    count_rows: bool,
) -> dict[str, Any]:
    zoom: int | None = None
    gridlines: bool | None = None
    rows = 0
    drawing_id: str | None = None
    with archive.open(target) as stream:
        # Streaming sobre worksheet XML interno del XLSX oficial generado.
        for event, element in ET.iterparse(  # noqa: S314
            stream, events=("start", "end")
        ):
            local = element.tag.rsplit("}", 1)[-1]
            if event == "start" and local == "sheetView":
                zoom_value = element.attrib.get("zoomScale")
                zoom = int(zoom_value) if zoom_value else None
                grid_value = element.attrib.get("showGridLines")
                gridlines = grid_value not in {"0", "false", "False"}
            elif event == "end" and local == "row" and count_rows:
                rows += 1
                element.clear()
            elif event == "start" and local == "drawing":
                drawing_id = element.attrib.get(f"{{{_REL_DOC_NS}}}id")
            elif event == "start" and local == "sheetData" and not count_rows:
                break
    return {"zoom": zoom, "gridlines": gridlines, "rows": rows, "drawing_id": drawing_id}


def _chart_count(archive: zipfile.ZipFile, sheet_target: str, drawing_id: str | None) -> int:
    if drawing_id is None:
        return 0
    sheet_dir = posixpath.dirname(sheet_target)
    sheet_name = posixpath.basename(sheet_target)
    rel_path = f"{sheet_dir}/_rels/{sheet_name}.rels"
    if rel_path not in archive.namelist():
        return 0
    relationships = ET.fromstring(archive.read(rel_path))  # noqa: S314
    target = next(
        (
            relation.attrib["Target"]
            for relation in relationships.findall(f"{{{_REL_PKG_NS}}}Relationship")
            if relation.attrib["Id"] == drawing_id
        ),
        None,
    )
    if target is None:
        return 0
    drawing_path = posixpath.normpath(posixpath.join(sheet_dir, target)).lstrip("/")
    drawing = ET.fromstring(archive.read(drawing_path))  # noqa: S314
    return len(drawing.findall(f".//{{{_CHART_NS}}}chart"))


def _chart_series_counts(
    archive: zipfile.ZipFile,
    sheet_target: str,
    drawing_id: str | None,
) -> list[int]:
    if drawing_id is None:
        return []
    sheet_dir = posixpath.dirname(sheet_target)
    sheet_name = posixpath.basename(sheet_target)
    sheet_rel_path = f"{sheet_dir}/_rels/{sheet_name}.rels"
    if sheet_rel_path not in archive.namelist():
        return []
    sheet_relationships = ET.fromstring(archive.read(sheet_rel_path))  # noqa: S314
    drawing_target = next(
        (
            relation.attrib["Target"]
            for relation in sheet_relationships.findall(f"{{{_REL_PKG_NS}}}Relationship")
            if relation.attrib["Id"] == drawing_id
        ),
        None,
    )
    if drawing_target is None:
        return []
    drawing_path = posixpath.normpath(posixpath.join(sheet_dir, drawing_target)).lstrip("/")
    drawing = ET.fromstring(archive.read(drawing_path))  # noqa: S314
    relationship_ids = [
        element.attrib[f"{{{_REL_DOC_NS}}}id"]
        for element in drawing.findall(f".//{{{_CHART_NS}}}chart")
    ]
    drawing_dir = posixpath.dirname(drawing_path)
    drawing_name = posixpath.basename(drawing_path)
    drawing_rel_path = f"{drawing_dir}/_rels/{drawing_name}.rels"
    relationships = ET.fromstring(archive.read(drawing_rel_path))  # noqa: S314
    targets = {
        relation.attrib["Id"]: relation.attrib["Target"]
        for relation in relationships.findall(f"{{{_REL_PKG_NS}}}Relationship")
    }
    output: list[int] = []
    for relationship_id in relationship_ids:
        chart_path = posixpath.normpath(
            posixpath.join(drawing_dir, targets[relationship_id])
        ).lstrip("/")
        chart = ET.fromstring(archive.read(chart_path))  # noqa: S314
        output.append(len(chart.findall(f".//{{{_CHART_NS}}}ser")))
    return output


def _hidden_columns(archive: zipfile.ZipFile, target: str) -> set[int]:
    root = ET.fromstring(archive.read(target))  # noqa: S314
    output: set[int] = set()
    columns = root.find(f"{{{_MAIN_NS}}}cols")
    if columns is None:
        return output
    for column in columns:
        if column.attrib.get("hidden") not in {"1", "true", "True"}:
            continue
        start = int(column.attrib["min"])
        end = int(column.attrib["max"])
        output.update(range(start, end + 1))
    return output


def _sheet_text(archive: zipfile.ZipFile, target: str) -> str:
    root = ET.fromstring(archive.read(target))  # noqa: S314
    values = [element.text or "" for element in root.findall(f".//{{{_MAIN_NS}}}t")]
    return " ".join(values)


def _summary_value_cells(path: Path) -> dict[str, Any]:
    workbook = load_workbook(path, read_only=True, data_only=False)
    try:
        if "Resumen" not in workbook.sheetnames:
            return {}
        sheet = workbook["Resumen"]
        rows = list(sheet.iter_rows(min_row=1, max_row=7))
        output: dict[str, Any] = {}
        wanted = {
            "Precio energía indexado",
            "DVC total",
            "Energía equivalente total",
            "Horas operacionales",
        }
        for row_index, row in enumerate(rows):
            for column_index, item in enumerate(row):
                if item.value not in wanted or row_index + 1 >= len(rows):
                    continue
                next_row = rows[row_index + 1]
                if column_index < len(next_row):
                    output[str(item.value)] = next_row[column_index]
        return output
    finally:
        workbook.close()


def validate_official_workbook(
    path: Path,
    *,
    expected_ma_intervals: dict[str, int],
    parameter_number_format: str = PRICE_NUMBER_FORMAT,
) -> OfficialWorkbookValidation:
    """Valida que el libro sea publicable sin edición manual posterior."""

    workbook_path = path.resolve()
    if not workbook_path.is_file():
        raise FileNotFoundError(workbook_path)
    checks: list[WorkbookCheck] = []
    required_sheets = {
        "Portada",
        "Resumen",
        "Metodologia",
        "Parametros",
        *MA_SHEET_BY_ZONE.values(),
        CONTRACT_SUMMARY_SHEET,
        CONTRACT_BLOCK_SHEET,
        DISTRIBUTOR_SUMMARY_SHEET,
        CODE_NORMALIZATION_SHEET,
        "Controles",
        "Fuentes",
        "Manifiesto",
    }

    with zipfile.ZipFile(workbook_path) as archive:
        targets = _workbook_sheet_targets(archive)
        missing = sorted(required_sheets - set(targets))
        _check(
            checks,
            "workbook.required_sheets",
            not missing,
            sorted(targets),
            sorted(required_sheets),
            "El workbook contiene todas las hojas productivas y de trazabilidad.",
        )
        expected_prefix = [
            "Portada",
            "Resumen",
            "Metodologia",
            CONTRACT_SUMMARY_SHEET,
            MA_SHEET_BY_ZONE["Z2"],
            MA_SHEET_BY_ZONE["Z3"],
        ]
        actual_order = list(targets)
        _check(
            checks,
            "workbook.sheet_order",
            actual_order[: len(expected_prefix)] == expected_prefix,
            actual_order[: len(expected_prefix)],
            expected_prefix,
            "El resumen contractual precede a las hojas MA y conserva la jerarquía editorial.",
        )

        view_failures: list[str] = []
        for name, target in targets.items():
            metadata = _sheet_metadata(
                archive,
                target,
                count_rows=name
                in {
                    *MA_SHEET_BY_ZONE.values(),
                    CONTRACT_SUMMARY_SHEET,
                    CONTRACT_BLOCK_SHEET,
                    DISTRIBUTOR_SUMMARY_SHEET,
                    CODE_NORMALIZATION_SHEET,
                },
            )
            if metadata["zoom"] != OFFICIAL_ZOOM or metadata["gridlines"] is not False:
                view_failures.append(
                    f"{name}:zoom={metadata['zoom']},gridlines={metadata['gridlines']}"
                )
            if name in MA_SHEET_BY_ZONE.values():
                zone = next(key for key, value in MA_SHEET_BY_ZONE.items() if value == name)
                expected_rows = expected_ma_intervals[zone] + 1
                _check(
                    checks,
                    f"workbook.{zone.casefold()}.interval_rows",
                    metadata["rows"] == expected_rows,
                    metadata["rows"],
                    expected_rows,
                    f"{name} contiene encabezado más un registro por intervalo esperado.",
                )
                charts = _chart_count(archive, target, metadata["drawing_id"])
                _check(
                    checks,
                    f"workbook.{zone.casefold()}.charts",
                    charts == 2,
                    charts,
                    2,
                    f"{name} contiene los gráficos de precios y MA.",
                )
                series_counts = _chart_series_counts(archive, target, metadata["drawing_id"])
                _check(
                    checks,
                    f"workbook.{zone.casefold()}.chart_series",
                    series_counts == [7, 1],
                    series_counts,
                    [7, 1],
                    f"{name} presenta precios/bandas y un MA limpio de una sola serie.",
                )
                hidden = _hidden_columns(archive, target)
                _check(
                    checks,
                    f"workbook.{zone.casefold()}.hidden_band_columns",
                    {15, 16, 17, 18}.issubset(hidden),
                    sorted(hidden),
                    [15, 16, 17, 18],
                    f"{name} oculta las columnas auxiliares de bandas contractuales.",
                )
            elif name in {
                CONTRACT_SUMMARY_SHEET,
                CONTRACT_BLOCK_SHEET,
                DISTRIBUTOR_SUMMARY_SHEET,
                CODE_NORMALIZATION_SHEET,
            }:
                _check(
                    checks,
                    f"workbook.{name}.rows",
                    metadata["rows"] > 1,
                    metadata["rows"],
                    "> 1",
                    f"{name} contiene información productiva además del encabezado.",
                )
        _check(
            checks,
            "workbook.sheet_views",
            not view_failures,
            view_failures,
            {"zoom": OFFICIAL_ZOOM, "gridlines": False},
            "Todas las hojas usan zoom 80 % y cuadrícula desactivada.",
        )
        note_fragment = "un DVC positivo representa una mayor valorización neta"
        note_locations = {
            name: note_fragment in _sheet_text(archive, targets[name])
            for name in ("Portada", "Resumen")
            if name in targets
        }
        _check(
            checks,
            "workbook.dvc_interpretation_note",
            note_locations == {"Portada": True, "Resumen": True},
            note_locations,
            {"Portada": True, "Resumen": True},
            "La interpretación económica del signo del DVC aparece en Portada y Resumen.",
        )

    summary = _summary_value_cells(workbook_path)
    expected_formats = {
        "Precio energía indexado": parameter_number_format,
        "DVC total": DVC_NUMBER_FORMAT,
        "Energía equivalente total": ENERGY_NUMBER_FORMAT,
        "Horas operacionales": HOURS_NUMBER_FORMAT,
    }
    format_failures = {
        label: getattr(summary.get(label), "number_format", None)
        for label, expected in expected_formats.items()
        if getattr(summary.get(label), "number_format", None) != expected
    }
    _check(
        checks,
        "workbook.summary.number_formats",
        not format_failures,
        format_failures,
        expected_formats,
        "El Resumen presenta precios, DVC, energía y horas con formatos oficiales.",
    )
    dvc_cell = summary.get("DVC total")
    dvc_color = None
    if dvc_cell is not None and dvc_cell.font is not None and dvc_cell.font.color is not None:
        color = dvc_cell.font.color
        dvc_color = color.rgb if color.type == "rgb" else None
    _check(
        checks,
        "workbook.summary.dvc_red",
        bool(dvc_color and str(dvc_color).upper().endswith("C00000")),
        dvc_color,
        "C00000",
        "El DVC final está destacado visualmente en rojo.",
    )

    passed = all(check.status == "PASS" for check in checks)
    return OfficialWorkbookValidation(
        workbook=workbook_path.name,
        status="PASS" if passed else "FAIL",
        manual_edit_required=not passed,
        checks=tuple(checks),
    )


def require_official_workbook(
    path: Path,
    *,
    expected_ma_intervals: dict[str, int],
    parameter_number_format: str = PRICE_NUMBER_FORMAT,
) -> OfficialWorkbookValidation:
    report = validate_official_workbook(
        path,
        expected_ma_intervals=expected_ma_intervals,
        parameter_number_format=parameter_number_format,
    )
    if not report.passed:
        failures = [check.to_dict() for check in report.checks if check.status == "FAIL"]
        raise DataContractError(
            "El workbook oficial requiere edición manual o incumple la política visual: "
            f"{failures}."
        )
    return report


__all__ = [
    "OfficialWorkbookValidation",
    "WorkbookCheck",
    "require_official_workbook",
    "validate_official_workbook",
]
