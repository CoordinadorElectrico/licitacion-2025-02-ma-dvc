"""Control opcional de paridad entre el motor Python y la plantilla Excel MA."""

from __future__ import annotations

import math
import tempfile
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.formula.translate import Translator

from ..domain.errors import DataContractError
from ..domain.period import Period, parse_period
from ..infrastructure.config import load_json_object, write_json_atomic
from ..infrastructure.csv_io import (
    get_first,
    normalize_header,
    parse_float,
    parse_int_like,
    read_csv_dicts,
)
from ..infrastructure.excel import recalculate_workbook_with_excel
from ..infrastructure.paths import resolve_path
from .project_configuration import ProjectConfiguration
from .reporting.ma_parameters import synchronize_ma_template_copy


@dataclass(frozen=True, slots=True)
class ExcelMaZoneValidation:
    """Resultado de paridad de una zona."""

    zone: str
    rows_compared: int
    pci_mismatch_count: int
    mai_mismatch_count: int
    price_mismatch_count: int
    max_abs_pci_delta: float
    max_abs_mai_delta: float
    max_abs_price_delta: float

    @property
    def passed(self) -> bool:
        """Indica si no existen diferencias fuera de tolerancia."""

        return (
            self.pci_mismatch_count == 0
            and self.mai_mismatch_count == 0
            and self.price_mismatch_count == 0
        )


@dataclass(frozen=True, slots=True)
class ExcelMaValidationReport:
    """Resultado completo del control Excel/Python."""

    period: str
    tolerance: float
    workbook_path: str
    zones: tuple[ExcelMaZoneValidation, ...]

    @property
    def passed(self) -> bool:
        """Estado global del control."""

        return all(zone.passed for zone in self.zones)

    def as_dict(self) -> dict[str, object]:
        """Entrega una representación serializable del resultado."""

        return {
            "period": self.period,
            "tolerance": self.tolerance,
            "workbook_path": self.workbook_path,
            "status": "PASS" if self.passed else "FAIL",
            "zones": [
                {
                    **asdict(zone),
                    "status": "PASS" if zone.passed else "FAIL",
                }
                for zone in self.zones
            ],
        }


def _safe_filename(value: object) -> str:
    """Normaliza un valor para utilizarlo de manera segura en un nombre de archivo."""

    return "".join(
        character if character.isalnum() or character in "._-" else "_"
        for character in str(value).strip()
    )


def _excel_cell_to_float(
    value: object,
    *,
    coordinate: str,
    field_name: str,
) -> float:
    """Convierte una celda Excel numérica y rechaza contenidos inválidos.

    El control Excel se ejecuta con ``data_only=True``. Por ello, una celda con
    fórmula sin valor cacheado se recibe como ``None`` y debe producir un error
    explícito, en lugar de convertirse silenciosamente o generar un ``TypeError``.
    """

    if value is None:
        raise DataContractError(
            f"La celda {coordinate} asociada a {field_name} está vacía. "
            "El workbook puede no haber sido recalculado correctamente."
        )

    if isinstance(value, bool):
        raise DataContractError(
            f"La celda {coordinate} asociada a {field_name} contiene "
            f"un valor booleano inesperado: {value!r}."
        )

    if isinstance(value, (int, float, Decimal)):
        numeric_value = float(value)
    elif isinstance(value, str):
        normalized = value.strip().replace(",", ".")

        if not normalized:
            raise DataContractError(
                f"La celda {coordinate} asociada a {field_name} contiene texto vacío."
            )

        try:
            numeric_value = float(Decimal(normalized))
        except InvalidOperation as exc:
            raise DataContractError(
                f"La celda {coordinate} asociada a {field_name} "
                f"no contiene un número válido: {value!r}."
            ) from exc
    else:
        raise DataContractError(
            f"La celda {coordinate} asociada a {field_name} contiene "
            f"un tipo no numérico: {type(value).__name__} ({value!r})."
        )

    if not math.isfinite(numeric_value):
        raise DataContractError(
            f"La celda {coordinate} asociada a {field_name} contiene "
            f"un número no finito: {numeric_value!r}."
        )

    return numeric_value


def _cmg_path(
    project: ProjectConfiguration,
    config: Mapping[str, Any],
    period: Period,
    *,
    bar_name: str,
    tension_kv: int,
) -> Path:
    """Resuelve la ruta del archivo CMg quinceminutal de una barra de oferta."""

    paths = config.get("paths")
    paths_cfg = paths if isinstance(paths, Mapping) else {}
    output = config.get("output")
    output_cfg = output if isinstance(output, Mapping) else {}
    processed = resolve_path(
        project.repo_root,
        str(paths_cfg.get("processed_dir", "data/processed")),
    )
    template = str(
        output_cfg.get(
            "template_15min",
            "{base}__{barra}__{tension}.csv",
        )
    )
    filename = template.format(
        base=f"cmg{period.yymm}_15min",
        barra=_safe_filename(bar_name),
        tension=tension_kv,
        yyyymm=period.yyyymm,
        yymm=period.yymm,
    )

    return (
        processed
        / period.yyyymm
        / str(output_cfg.get("domain_subdir", "ma"))
        / str(output_cfg.get("stage_subdir_15min", "15min"))
        / filename
    ).resolve()


def _mai_path(
    project: ProjectConfiguration,
    config: Mapping[str, Any],
    period: Period,
    *,
    zone: str,
    mai_dir: Path | None = None,
) -> Path:
    """Resuelve la ruta del resultado MAi quinceminutal de una zona."""

    paths = config.get("paths")
    paths_cfg = paths if isinstance(paths, Mapping) else {}
    output = config.get("output")
    output_cfg = output if isinstance(output, Mapping) else {}
    processed = resolve_path(
        project.repo_root,
        str(paths_cfg.get("processed_dir", "data/processed")),
    )
    template = str(
        output_cfg.get(
            f"template_mai_15min_{zone}",
            f"mai_15min__{zone}__{{yyyymm}}.csv",
        )
    )
    filename = template.format(yyyymm=period.yyyymm)

    if mai_dir is not None:
        return (mai_dir.resolve() / filename).resolve()

    return (
        processed
        / period.yyyymm
        / str(output_cfg.get("domain_subdir", "ma"))
        / str(output_cfg.get("stage_subdir_mai_15min", "mai_15min"))
        / filename
    ).resolve()


TEMPLATE_INPUT_HEADERS = (
    "hora_correlativo",
    "nombre_barra",
    "tension",
    "fecha",
    "hora",
    "cmg_clp_kwh",
    "cmg_usd_mwh",
    "nombre_barra_cmg",
    "usd",
)


def _template_input_values(
    row: Mapping[str, Any],
    *,
    index: int,
    bar_name: str,
    tension_kv: int,
) -> tuple[object, ...]:
    """Construye A:I con tipos Excel explícitos y determinísticos.

    Los valores provenientes de ``csv.DictReader`` son cadenas. Las columnas
    numéricas deben convertirse antes de escribirlas en la plantilla. De lo
    contrario, Excel compara texto contra los umbrales numéricos del MA y puede
    seleccionar incorrectamente el límite superior.
    """

    return (
        index,
        bar_name,
        tension_kv,
        get_first(row, ("FECHA", "fecha", "Fecha_Medicion")),
        parse_int_like(
            get_first(row, ("HORA", "hora")),
            field_name=f"HORA fila {index}",
        ),
        parse_float(
            get_first(row, ("CMg[CLP/KWh]", "cmg_clp_kwh")),
            field_name=f"CMg[CLP/KWh] fila {index}",
        ),
        parse_float(
            get_first(row, ("CMg[USD/MWh]", "cmg_usd_mwh", "CMg")),
            field_name=f"CMg[USD/MWh] fila {index}",
        ),
        str(get_first(row, ("nombre_barra_cmg",), default="")).strip(),
        parse_float(
            get_first(row, ("USD", "usd")),
            field_name=f"USD fila {index}",
        ),
    )


def _validate_template_input_headers(sheet: Any) -> None:
    """Valida que A:I correspondan al contrato histórico esperado."""

    observed = tuple(
        normalize_header(sheet.cell(row=1, column=column).value) for column in range(1, 10)
    )

    if observed != TEMPLATE_INPUT_HEADERS:
        raise DataContractError(
            "La hoja base MA no tiene el esquema A:I esperado. "
            f"Esperado={TEMPLATE_INPUT_HEADERS}; observado={observed}."
        )


def _validate_numeric_excel_input(
    sheet: Any,
    *,
    row_number: int,
    column_number: int,
    field_name: str,
) -> None:
    """Confirma que una entrada crítica quedó serializada como número Excel."""

    cell = sheet.cell(row=row_number, column=column_number)
    value = cell.value

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DataContractError(
            f"La celda {cell.coordinate} asociada a {field_name} no quedó "
            f"como número Excel: {value!r} ({type(value).__name__})."
        )

    if cell.data_type != "n":
        raise DataContractError(
            f"La celda {cell.coordinate} asociada a {field_name} quedó con "
            f"data_type={cell.data_type!r}; se esperaba 'n'."
        )


def _populate_formula_sheet(
    sheet: Any,
    *,
    rows: list[dict[str, str]],
    bar_name: str,
    tension_kv: int,
) -> None:
    """Carga A:I como datos tipados y replica las fórmulas históricas J:K."""

    _validate_template_input_headers(sheet)

    source_j_value = sheet["J2"].value
    source_k_value = sheet["K2"].value

    if not isinstance(source_j_value, str) or not source_j_value.startswith("="):
        raise DataContractError(
            "La celda J2 de la hoja base no contiene una fórmula válida para PCi."
        )

    if not isinstance(source_k_value, str) or not source_k_value.startswith("="):
        raise DataContractError(
            "La celda K2 de la hoja base no contiene una fórmula válida para MAi."
        )

    for index, row in enumerate(rows, start=1):
        excel_row = index + 1
        values = _template_input_values(
            row,
            index=index,
            bar_name=bar_name,
            tension_kv=tension_kv,
        )

        for column, value in enumerate(values, start=1):
            sheet.cell(row=excel_row, column=column, value=value)

        # G es la entrada de las bandas. Debe ser un número Excel real, no texto.
        _validate_numeric_excel_input(
            sheet,
            row_number=excel_row,
            column_number=7,
            field_name="CMg[USD/MWh]",
        )

        target_j = f"J{excel_row}"
        target_k = f"K{excel_row}"
        sheet[target_j] = Translator(
            source_j_value,
            origin="J2",
        ).translate_formula(target_j)
        sheet[target_k] = Translator(
            source_k_value,
            origin="K2",
        ).translate_formula(target_k)


def _compare_zone(
    *,
    workbook_path: Path,
    sheet_name: str,
    python_rows: list[dict[str, str]],
    zone: str,
    tolerance: float,
) -> ExcelMaZoneValidation:
    """Compara, fila a fila, el resultado Excel con el resultado Python."""

    workbook = load_workbook(workbook_path, data_only=True, read_only=True)

    try:
        if sheet_name not in workbook.sheetnames:
            raise DataContractError(
                f"No existe la hoja {sheet_name!r} en el workbook de validación."
            )

        sheet = workbook[sheet_name]

        pci_mismatches = 0
        mai_mismatches = 0
        price_mismatches = 0
        max_pci_delta = 0.0
        max_mai_delta = 0.0
        max_price_delta = 0.0

        for index, row in enumerate(python_rows, start=1):
            excel_row = index + 1
            pci_cell = sheet.cell(row=excel_row, column=10)
            mai_cell = sheet.cell(row=excel_row, column=11)

            excel_pci = _excel_cell_to_float(
                pci_cell.value,
                coordinate=pci_cell.coordinate,
                field_name="PCi",
            )
            excel_mai = _excel_cell_to_float(
                mai_cell.value,
                coordinate=mai_cell.coordinate,
                field_name="MAi",
            )
            python_pci = parse_float(
                get_first(
                    row,
                    ("pci_usd_mwh", "precio_contrato_usd_mwh"),
                ),
                field_name="pci_usd_mwh",
            )
            python_mai = parse_float(
                get_first(row, ("mai_usd_mwh",)),
                field_name="mai_usd_mwh",
            )
            price_raw = get_first(
                row,
                ("precio_energia_indexado_usd_mwh",),
                default="",
            )
            python_price = (
                parse_float(
                    price_raw,
                    field_name="precio_energia_indexado_usd_mwh",
                )
                if str(price_raw).strip()
                else python_pci - python_mai
            )
            excel_price = excel_pci - excel_mai

            pci_delta = abs(excel_pci - python_pci)
            mai_delta = abs(excel_mai - python_mai)
            price_delta = abs(excel_price - python_price)

            max_pci_delta = max(max_pci_delta, pci_delta)
            max_mai_delta = max(max_mai_delta, mai_delta)
            max_price_delta = max(max_price_delta, price_delta)

            if pci_delta > tolerance:
                pci_mismatches += 1
            if mai_delta > tolerance:
                mai_mismatches += 1
            if price_delta > tolerance:
                price_mismatches += 1

        return ExcelMaZoneValidation(
            zone=zone,
            rows_compared=len(python_rows),
            pci_mismatch_count=pci_mismatches,
            mai_mismatch_count=mai_mismatches,
            price_mismatch_count=price_mismatches,
            max_abs_pci_delta=max_pci_delta,
            max_abs_mai_delta=max_mai_delta,
            max_abs_price_delta=max_price_delta,
        )
    finally:
        workbook.close()


def validate_excel_ma(
    project: ProjectConfiguration,
    period: str | Period,
    *,
    tolerance: float = 1e-9,
    output_json: Path | None = None,
    keep_workbook: Path | None = None,
    mai_dir: Path | None = None,
) -> ExcelMaValidationReport:
    """Construye un workbook independiente y compara Excel contra Python."""

    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("La tolerancia debe ser un número finito mayor o igual que cero.")

    parsed = parse_period(period)
    config_path = (project.repo_root / "config" / "cmg_extract.json").resolve()
    config = load_json_object(config_path)
    paths = config.get("paths")
    paths_cfg = paths if isinstance(paths, Mapping) else {}
    input_config = config.get("input")
    input_cfg = input_config if isinstance(input_config, Mapping) else {}
    delimiter = str(input_cfg.get("delimiter", ";"))
    encoding = str(input_cfg.get("encoding", "utf-8"))
    template_path = resolve_path(
        project.repo_root,
        str(
            paths_cfg.get(
                "template_ma_path",
                "templates/ma/MA_Licitacion2025_02_template.xlsx",
            )
        ),
    )

    if not template_path.is_file():
        raise FileNotFoundError(f"No existe la plantilla MA: {template_path}")

    with tempfile.TemporaryDirectory(
        prefix=f"excel_ma_validation_{parsed.yyyymm}_"
    ) as temporary_dir:
        workbook_path = Path(temporary_dir) / f"excel_ma_validation__{parsed.yyyymm}.xlsx"
        workbook = load_workbook(template_path)
        try:
            synchronize_ma_template_copy(workbook, project, parsed, formula_control=True)
            mechanism_sheet_name = "Mecanismo_Ajuste_Precios"
            base_sheet = "cmgYYMM_1h__BARRA"

            missing_sheets = [
                sheet_name
                for sheet_name in (mechanism_sheet_name, base_sheet)
                if sheet_name not in workbook.sheetnames
            ]
            if missing_sheets:
                raise DataContractError(
                    "La plantilla MA no contiene las hojas obligatorias: "
                    + ", ".join(missing_sheets)
                )

            workbook[mechanism_sheet_name]["M2"] = date(
                parsed.year,
                parsed.month,
                1,
            )
            sheet_names: dict[str, str] = {}
            python_rows_by_zone: dict[str, list[dict[str, str]]] = {}

            for offer_point in project.contract.offer_points:
                zone = offer_point.zone.value.lower()
                cmg_path = _cmg_path(
                    project,
                    config,
                    parsed,
                    bar_name=offer_point.source_bar_name,
                    tension_kv=offer_point.tension_kv,
                )
                mai_path = _mai_path(
                    project,
                    config,
                    parsed,
                    zone=zone,
                    mai_dir=mai_dir,
                )

                if not cmg_path.is_file():
                    raise FileNotFoundError(
                        f"No existe el archivo CMg requerido para {zone}: {cmg_path}"
                    )
                if not mai_path.is_file():
                    raise FileNotFoundError(
                        f"No existe el archivo MAi requerido para {zone}: {mai_path}"
                    )

                cmg_rows = read_csv_dicts(
                    cmg_path,
                    delimiter=delimiter,
                    encoding=encoding,
                )
                python_rows = read_csv_dicts(
                    mai_path,
                    delimiter=delimiter,
                    encoding=encoding,
                )

                if not cmg_rows:
                    raise DataContractError(
                        f"El archivo CMg de {zone} no contiene registros: {cmg_path}"
                    )
                if not python_rows:
                    raise DataContractError(
                        f"El archivo MAi de {zone} no contiene registros: {mai_path}"
                    )
                if len(cmg_rows) != len(python_rows):
                    raise DataContractError(
                        f"Filas incompatibles para {zone}: "
                        f"CMg={len(cmg_rows)}, MAi={len(python_rows)}."
                    )

                sheet = workbook.copy_worksheet(workbook[base_sheet])
                sheet.title = f"excel_{zone}"
                _populate_formula_sheet(
                    sheet,
                    rows=cmg_rows,
                    bar_name=offer_point.source_bar_name,
                    tension_kv=offer_point.tension_kv,
                )
                sheet_names[zone] = sheet.title
                python_rows_by_zone[zone] = python_rows

            del workbook[base_sheet]
            workbook.save(workbook_path)
        finally:
            workbook.close()

        recalculate_workbook_with_excel(workbook_path)

        zones = tuple(
            _compare_zone(
                workbook_path=workbook_path,
                sheet_name=sheet_names[zone],
                python_rows=python_rows_by_zone[zone],
                zone=zone,
                tolerance=tolerance,
            )
            for zone in sorted(sheet_names)
        )

        reported_workbook_path = "<temporal-eliminado-tras-validacion>"

        if keep_workbook is not None:
            resolved_keep_workbook = keep_workbook.expanduser().resolve()
            resolved_keep_workbook.parent.mkdir(parents=True, exist_ok=True)
            resolved_keep_workbook.write_bytes(workbook_path.read_bytes())
            reported_workbook_path = resolved_keep_workbook.as_posix()

        report = ExcelMaValidationReport(
            period=parsed.iso,
            tolerance=tolerance,
            workbook_path=reported_workbook_path,
            zones=zones,
        )

        if output_json is not None:
            write_json_atomic(output_json, report.as_dict())

        return report


__all__ = [
    "ExcelMaValidationReport",
    "ExcelMaZoneValidation",
    "validate_excel_ma",
]
