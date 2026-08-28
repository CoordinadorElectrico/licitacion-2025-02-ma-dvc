"""Política visual única del workbook oficial MA/DVC."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, cast

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

BLUE = "163A5F"
TEAL = "0F6B78"
LIGHT_BLUE = "DCEAF7"
LIGHT_TEAL = "DDEFF0"
LIGHT_GREY = "EEF2F5"
DARK = "1F2933"
WHITE = "FFFFFF"
GREEN = "E2F0D9"
AMBER = "FFF2CC"
RED_FILL = "FCE4D6"
DVC_RED = "C00000"
THIN_GREY = Side(style="thin", color="CAD2D9")

OFFICIAL_ZOOM = 80
PRICE_NUMBER_FORMAT = "#,##0.000000"
DVC_NUMBER_FORMAT = "#,##0;[Red]-#,##0"
DVC_DETAIL_NUMBER_FORMAT = "#,##0.000000;[Red]-#,##0.000000"
ENERGY_NUMBER_FORMAT = "#,##0"
ENERGY_DETAIL_NUMBER_FORMAT = "#,##0.000000"
HOURS_NUMBER_FORMAT = "0"
COUNT_NUMBER_FORMAT = "#,##0"


def excel_value(value: object) -> object:
    """Convierte texto decimal a número Excel sin alterar la precisión almacenada fuera del libro."""

    if value is None:
        return None
    if isinstance(value, bool | int | float | Decimal):
        return float(value) if isinstance(value, Decimal) else value
    text = str(value).strip()
    if not text:
        return None
    normalized = text.replace(" ", "").replace(",", ".")
    try:
        return float(Decimal(normalized))
    except InvalidOperation:
        return text


def cell(
    sheet: Any,
    value: object,
    *,
    style: str = "body",
    number_format: str | None = None,
) -> Any:
    """Crea una celda write-only con la identidad visual oficial."""

    output: Any = WriteOnlyCell(sheet, value=cast(Any, value))
    if style == "title":
        output.font = Font(name="Aptos Display", size=20, bold=True, color=WHITE)
        output.fill = PatternFill("solid", fgColor=BLUE)
        output.alignment = Alignment(vertical="center")
    elif style == "section":
        output.font = Font(name="Aptos", size=12, bold=True, color=WHITE)
        output.fill = PatternFill("solid", fgColor=TEAL)
        output.alignment = Alignment(vertical="center")
    elif style == "header":
        output.font = Font(name="Aptos", size=10, bold=True, color=WHITE)
        output.fill = PatternFill("solid", fgColor=BLUE)
        output.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        output.border = Border(bottom=THIN_GREY)
    elif style == "kpi_label":
        output.font = Font(name="Aptos", size=9, bold=True, color=DARK)
        output.fill = PatternFill("solid", fgColor=LIGHT_BLUE)
        output.alignment = Alignment(wrap_text=True)
    elif style == "kpi_value":
        output.font = Font(name="Aptos Display", size=16, bold=True, color=BLUE)
        output.fill = PatternFill("solid", fgColor="F7FAFC")
    elif style == "kpi_dvc":
        output.font = Font(name="Aptos Display", size=16, bold=True, color=DVC_RED)
        output.fill = PatternFill("solid", fgColor=RED_FILL)
    elif style == "note":
        output.font = Font(name="Aptos", size=8, italic=True, color="5B6573")
        output.fill = PatternFill("solid", fgColor="F7FAFC")
        output.alignment = Alignment(vertical="top", wrap_text=True)
    elif style == "pass":
        output.font = Font(name="Aptos", size=10, bold=True, color="375623")
        output.fill = PatternFill("solid", fgColor=GREEN)
    elif style == "warning":
        output.font = Font(name="Aptos", size=10, bold=True, color="7F6000")
        output.fill = PatternFill("solid", fgColor=AMBER)
    elif style == "fail":
        output.font = Font(name="Aptos", size=10, bold=True, color="9C0006")
        output.fill = PatternFill("solid", fgColor=RED_FILL)
    else:
        output.font = Font(name="Aptos", size=10, color=DARK)
        output.alignment = Alignment(vertical="top", wrap_text=False)
    if number_format:
        output.number_format = number_format
    return output


def styled_row(sheet: Any, values: Sequence[object], *, style: str = "body") -> list[Any]:
    return [cell(sheet, value, style=style) for value in values]


@dataclass(slots=True)
class AutoWidthTracker:
    """Aproxima Autoajustar columna de Excel con límites publicables."""

    widths: dict[int, float] = field(default_factory=dict)

    @staticmethod
    def _width(value: object) -> float:
        if value is None:
            return 0
        lines = str(value).splitlines() or [""]
        return float(max(len(line) for line in lines))

    def observe(self, values: Sequence[object]) -> None:
        for index, value in enumerate(values, start=1):
            self.widths[index] = max(self.widths.get(index, 0), self._width(value))

    def apply(
        self,
        sheet: Any,
        *,
        minimums: Mapping[int, float] | None = None,
        maximum: float = 72,
        padding: float = 2,
    ) -> None:
        floors = minimums or {}
        columns = set(self.widths) | set(floors)
        for index in sorted(columns):
            observed = self.widths.get(index, 0) + padding
            floor = floors.get(index, 9)
            sheet.column_dimensions[get_column_letter(index)].width = min(
                maximum,
                max(floor, observed),
            )


def set_widths(sheet: Any, widths: Mapping[int, float]) -> None:
    for column, width in widths.items():
        sheet.column_dimensions[get_column_letter(column)].width = width


def configure_sheet_view(sheet: Any) -> None:
    """Aplica la vista oficial exigida a cada hoja."""

    sheet.sheet_view.showGridLines = False
    sheet.sheet_view.zoomScale = OFFICIAL_ZOOM
    sheet.sheet_view.zoomScaleNormal = OFFICIAL_ZOOM


def write_table_sheet(
    workbook: Workbook,
    name: str,
    headers: Sequence[str],
    rows: Iterable[Mapping[str, object]],
    *,
    widths: Mapping[int, float] | None = None,
    number_formats: Mapping[str, str] | None = None,
) -> tuple[str, int]:
    """Escribe una tabla oficial con autoajuste calculado antes del streaming."""

    materialized = [dict(row) for row in rows]
    tracker = AutoWidthTracker()
    tracker.observe(headers)
    for row in materialized:
        tracker.observe([row.get(header, "") for header in headers])

    sheet = workbook.create_sheet(name)
    configure_sheet_view(sheet)
    sheet.freeze_panes = "A2"
    tracker.apply(
        sheet,
        minimums=widths
        or {index: min(28, max(12, len(header) + 2)) for index, header in enumerate(headers, 1)},
    )
    sheet.append(styled_row(sheet, headers, style="header"))
    formats = number_formats or {}
    for row in materialized:
        raw_values = [row.get(header, "") for header in headers]
        sheet.append(
            [
                cell(
                    sheet,
                    excel_value(value),
                    number_format=formats.get(header),
                )
                for header, value in zip(headers, raw_values, strict=True)
            ]
        )
    count = len(materialized)
    if headers:
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{count + 1}"
    return name, count
