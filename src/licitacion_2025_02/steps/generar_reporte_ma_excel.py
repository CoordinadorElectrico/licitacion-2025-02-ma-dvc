#!/usr/bin/env python3
"""Genera el reporte MA desde resultados calculados previamente en Python."""

from __future__ import annotations

import argparse
import logging
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from openpyxl import load_workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.chart.marker import Marker
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.drawing.line import LineProperties
from openpyxl.utils import get_column_letter
from openpyxl.workbook.properties import CalcProperties

from licitacion_2025_02.application.project_configuration import (
    load_project_configuration,
)
from licitacion_2025_02.application.run_context import utc_now_iso
from licitacion_2025_02.application.reporting.ma_parameters import synchronize_ma_template_copy
from licitacion_2025_02.domain.rounding import PARAMETER_NUMBER_FORMAT, ROUNDING_NOTE
from licitacion_2025_02.domain.artifacts import MAIntervalV2
from licitacion_2025_02.domain.errors import DataContractError
from licitacion_2025_02.domain.period import Period, parse_period
from licitacion_2025_02.domain.pricing import calculate_indexed_energy_price
from licitacion_2025_02.domain.units import as_decimal
from licitacion_2025_02.infrastructure.config import (
    load_json_object,
    write_json_atomic,
)
from licitacion_2025_02.infrastructure.csv_io import (
    get_first,
    normalize_header,
    parse_float,
    read_csv_dicts,
)
from licitacion_2025_02.infrastructure.hashing import fingerprint_file
from licitacion_2025_02.infrastructure.logging import configure_logging
from licitacion_2025_02.infrastructure.paths import (
    execution_reference_root,
    find_project_root,
    resolve_path,
)

LOGGER = logging.getLogger("ma_excel")

REPORT_ENGINE = "openpyxl"
CALCULATION_ENGINE = "python_decimal"


def safe_filename(value: object) -> str:
    """Normaliza un valor para un nombre de archivo."""

    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(value).strip())


def safe_sheet_name(name: str) -> str:
    """Normaliza un nombre según las restricciones de Excel."""

    normalized = re.sub(r"[:\\/?*\[\]]+", "_", name.strip())
    return normalized[:31]


def configure_workbook_recalculation(workbook: Any) -> None:
    """Solicita recálculo de fórmulas auxiliares al abrir el reporte."""

    workbook.calculation = CalcProperties(
        calcMode="auto",
        fullCalcOnLoad=True,
        forceFullCalc=True,
    )


def set_report_month(workbook: Any, period: Period) -> None:
    """Actualiza el mes visible de la plantilla."""

    sheet_name = "Mecanismo_Ajuste_Precios"

    if sheet_name not in workbook.sheetnames:
        raise DataContractError(
            f"La plantilla no contiene la hoja {sheet_name!r}."
        )

    sheet = workbook[sheet_name]
    sheet["M2"] = period.first_day
    sheet["M2"].number_format = "mmmm yyyy"


def create_sheet_from_base(
    workbook: Any,
    *,
    base_sheet_name: str,
    new_sheet_name: str,
) -> Any:
    """Copia la hoja base conservando formato, anchos y gráfico."""

    if base_sheet_name not in workbook.sheetnames:
        raise DataContractError(
            f"No existe la hoja base {base_sheet_name!r}. "
            f"Hojas disponibles: {workbook.sheetnames}."
        )

    sheet = workbook.copy_worksheet(workbook[base_sheet_name])
    sheet.title = safe_sheet_name(new_sheet_name)
    return sheet


def template_headers(sheet: Any) -> list[str]:
    """Obtiene los encabezados A:I de la hoja base."""

    headers: list[str] = []

    for column in range(1, 10):
        value = sheet.cell(row=1, column=column).value
        if value is None or str(value).strip() == "":
            raise DataContractError(
                f"Falta encabezado en {sheet.title}, columna {column}."
            )
        headers.append(str(value).strip())

    return headers


def clear_report_data(sheet: Any) -> None:
    """Limpia datos y fórmulas heredadas de la hoja base."""

    for row in range(2, sheet.max_row + 1):
        for column in range(1, 12):
            sheet.cell(row=row, column=column).value = None


def template_value(
    *,
    header: str,
    source_row: Mapping[str, Any],
    interval_index: int,
    bar_name: str,
    tension_kv: int,
) -> Any:
    """Deriva una columna A:I desde el CSV CMg original."""

    normalized = normalize_header(header)

    if normalized in {
        normalize_header(key) for key in source_row
    }:
        return get_first(source_row, (header,), default="")

    if normalized in {
        "hora_correlativo",
        "correlativo",
        "intervalo_correlativo",
    }:
        return interval_index

    if normalized in {"nombre_barra", "barra", "barra_oferta"}:
        return bar_name

    if normalized in {"tension", "kv"}:
        return tension_kv

    if "fecha" in normalized:
        return get_first(
            source_row,
            ("FECHA", "fecha", "Fecha_Medicion"),
            default="",
        )

    if normalized in {"hora", "hora_medicion", "hora_medida"}:
        return get_first(source_row, ("HORA", "hora"), default="")

    if "minuto" in normalized:
        return get_first(source_row, ("MINUTO", "minuto"), default="")

    if "cuarto" in normalized:
        return get_first(
            source_row,
            ("Cuarto de Hora", "cuarto_hora"),
            default=((interval_index - 1) % 4) + 1,
        )

    if "cmg" in normalized or "costo_marginal" in normalized:
        return get_first(
            source_row,
            ("CMg[USD/MWh]", "cmg_usd_mwh", "CMg"),
            default="",
        )

    if normalized == "usd":
        return get_first(source_row, ("USD",), default="")

    return ""


def input_cmg_path(
    *,
    processed_dir: Path,
    period: Period,
    bar_name: str,
    tension_kv: int,
    config: Mapping[str, Any],
) -> Path:
    """Resuelve el CMg 15min utilizado por el reporte."""

    output = config.get("output")
    output_cfg = output if isinstance(output, Mapping) else {}
    domain = str(output_cfg.get("domain_subdir", "ma")).strip()
    stage = str(output_cfg.get("stage_subdir_15min", "15min")).strip()
    template = str(
        output_cfg.get(
            "template_15min",
            "{base}__{barra}__{tension}.csv",
        )
    )
    filename = template.format(
        base=f"cmg{period.yymm}_15min",
        barra=safe_filename(bar_name),
        tension=tension_kv,
        yyyymm=period.yyyymm,
        yymm=period.yymm,
    )
    return (
        processed_dir / period.yyyymm / domain / stage / filename
    ).resolve()


def input_mai_path(
    *,
    processed_dir: Path,
    period: Period,
    zone: str,
    config: Mapping[str, Any],
    mai_dir_override: Path | None = None,
) -> Path:
    """Resuelve el MAi Python utilizado por el reporte."""

    output = config.get("output")
    output_cfg = output if isinstance(output, Mapping) else {}
    domain = str(output_cfg.get("domain_subdir", "ma")).strip()
    stage = str(
        output_cfg.get("stage_subdir_mai_15min", "mai_15min")
    ).strip()
    template = str(
        output_cfg.get(
            f"template_mai_15min_{zone}",
            f"mai_15min__{zone}__{{yyyymm}}.csv",
        )
    )
    filename = template.format(yyyymm=period.yyyymm)

    if mai_dir_override is not None:
        return (mai_dir_override.resolve() / filename).resolve()

    return (
        processed_dir
        / period.yyyymm
        / domain
        / stage
        / filename
    ).resolve()


def validate_input_alignment(
    cmg_rows: Sequence[Mapping[str, Any]],
    mai_rows: Sequence[Mapping[str, Any]],
    *,
    source_name: str,
) -> None:
    """Verifica que el reporte no mezcle CMg y MAi de ejecuciones distintas."""

    if len(cmg_rows) != len(mai_rows):
        raise DataContractError(
            f"Cantidad de filas incompatible en {source_name}: "
            f"CMg={len(cmg_rows)}, MAi={len(mai_rows)}."
        )

    for index, (cmg_row, mai_row) in enumerate(
        zip(cmg_rows, mai_rows, strict=True),
        start=1,
    ):
        cmg_source = as_decimal(
            get_first(
                cmg_row,
                ("CMg[USD/MWh]", "cmg_usd_mwh", "CMg"),
            ),
            field_name=f"CMg fila {index}",
        )
        cmg_mai = as_decimal(
            get_first(mai_row, ("cmg_usd_mwh",)),
            field_name=f"CMg MAi fila {index}",
        )

        if cmg_source != cmg_mai:
            raise DataContractError(
                f"CMg desalineado en {source_name}, fila {index}: "
                f"fuente={cmg_source}, MAi={cmg_mai}."
            )


def populate_data_sheet(
    sheet: Any,
    *,
    cmg_rows: list[dict[str, str]],
    mai_rows: list[dict[str, str]],
    bar_name: str,
    tension_kv: int,
) -> None:
    """Carga A:I desde CMg y J:K desde el motor Python."""

    headers = template_headers(sheet)
    clear_report_data(sheet)

    for interval_index, (cmg_row, mai_row) in enumerate(
        zip(cmg_rows, mai_rows, strict=True),
        start=1,
    ):
        excel_row = interval_index + 1

        for column, header in enumerate(headers, start=1):
            sheet.cell(
                row=excel_row,
                column=column,
                value=template_value(
                    header=header,
                    source_row=cmg_row,
                    interval_index=interval_index,
                    bar_name=bar_name,
                    tension_kv=tension_kv,
                ),
            )

        sheet.cell(
            row=excel_row,
            column=10,
            value=parse_float(
                get_first(mai_row, ("pci_usd_mwh",)),
                field_name="pci_usd_mwh",
            ),
        )
        sheet.cell(
            row=excel_row,
            column=11,
            value=parse_float(
                get_first(mai_row, ("mai_usd_mwh",)),
                field_name="mai_usd_mwh",
            ),
        )

    sheet.freeze_panes = "A2"


def ensure_line(series: Any) -> Any:
    """Garantiza propiedades de línea para una serie openpyxl."""

    if series.graphicalProperties is None:
        series.graphicalProperties = GraphicalProperties()
    if series.graphicalProperties.line is None:
        series.graphicalProperties.line = LineProperties()
    return series.graphicalProperties.line


def add_chart(
    sheet: Any,
    *,
    last_row: int,
    thresholds: Sequence[tuple[str, float]],
) -> None:
    """Agrega gráfico CMg/PCi y bandas derivadas del contrato."""

    sheet._charts = []

    if last_row < 3:
        return

    start_column = 27
    end_column = start_column + len(thresholds) - 1

    for index, (label, value) in enumerate(thresholds):
        column = start_column + index
        sheet.cell(row=1, column=column, value=label)

        for row in range(2, last_row + 1):
            sheet.cell(row=row, column=column, value=value)

        sheet.column_dimensions[get_column_letter(column)].hidden = True

    chart = LineChart()
    chart.title = "CMg y PCi · serie 15min calculada en Python"
    chart.y_axis.title = "US$/MWh"
    chart.x_axis.title = "intervalo quinceminutal"
    chart.visible_cells_only = False
    chart.plot_area.graphicalProperties = GraphicalProperties(
        solidFill="FFFFFF"
    )
    chart.graphical_properties = GraphicalProperties(
        solidFill="FFFFFF"
    )
    chart.legend = None

    categories = Reference(
        sheet,
        min_col=1,
        min_row=2,
        max_row=last_row,
    )
    chart.set_categories(categories)

    chart.add_data(
        Reference(
            sheet,
            min_col=start_column,
            min_row=1,
            max_col=end_column,
            max_row=last_row,
        ),
        titles_from_data=True,
    )
    chart.add_data(
        Reference(
            sheet,
            min_col=7,
            min_row=1,
            max_row=last_row,
        ),
        titles_from_data=True,
    )
    chart.add_data(
        Reference(
            sheet,
            min_col=10,
            min_row=1,
            max_row=last_row,
        ),
        titles_from_data=True,
    )

    for series in chart.series:
        line = ensure_line(series)
        line.width = 10000
        series.marker = Marker(symbol="none")

    chart.series[-2].graphicalProperties.line.solidFill = "FF0000"
    chart.series[-1].graphicalProperties.line.solidFill = "0070C0"
    sheet.add_chart(chart, "M2")


def add_python_parameters_sheet(
    workbook: Any,
    *,
    price_result: Any,
    project: Any,
) -> None:
    """Agrega una hoja de parámetros calculados sin depender de fórmulas Excel."""

    sheet_name = "Parametros_Python"

    if sheet_name in workbook.sheetnames:
        del workbook[sheet_name]

    sheet = workbook.create_sheet(sheet_name, 1)
    sheet.append(["Parámetro", "Valor", "Unidad / detalle"])
    rows = [
        ("Período", price_result.period.iso, ""),
        ("Motor de cálculo", CALCULATION_ENGINE, ""),
        (
            "P0",
            float(price_result.price_base_usd_mwh),
            "US$/MWh",
        ),
        ("a1", float(price_result.coefficient_a1), ""),
        ("a2", float(price_result.coefficient_a2), ""),
        (
            "Index_2(0)",
            float(price_result.index_2_base),
            "CPI promedio base",
        ),
        (
            "Index_2(m)",
            float(price_result.index_2_current),
            "CPI promedio mensual",
        ),
        (
            "PrecioEnergía(m)",
            float(price_result.price_energy_usd_mwh),
            "US$/MWh",
        ),
        (
            "PMMe",
            float(project.contract.ma.pmme_usd_mwh),
            "US$/MWh",
        ),
    ]

    for label, value in (
        project.contract.thresholds.as_labelled_mapping().items()
    ):
        rows.append(
            (
                f"Umbral {label}",
                float(value),
                "US$/MWh",
            )
        )

    for row in rows:
        sheet.append(row)
    if project.contract.rounding.enabled:
        parameter_names = {"P0", "Index_2(0)", "Index_2(m)", "PrecioEnergía(m)", "PMMe"}
        for row in sheet.iter_rows(min_row=2):
            if row[0].value in parameter_names or str(row[0].value).startswith("Umbral "):
                row[1].number_format = PARAMETER_NUMBER_FORMAT
        sheet.append(["Política numérica", project.contract.rounding.policy_id, ROUNDING_NOTE])
        from openpyxl.styles import Alignment
        sheet.cell(sheet.max_row, 3).alignment = Alignment(wrap_text=True, vertical="top")
        sheet.row_dimensions[sheet.max_row].height = 150

    sheet.freeze_panes = "A2"
    sheet.column_dimensions["A"].width = 28
    sheet.column_dimensions["B"].width = 24
    sheet.column_dimensions["C"].width = 28


def build_arg_parser() -> argparse.ArgumentParser:
    """Construye la interfaz de generación del reporte."""

    parser = argparse.ArgumentParser(
        description=(
            "Genera el Excel MA desde CMg y MAi ya calculados en Python. "
            "Microsoft Excel no es requerido para generar el reporte."
        )
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--periodo", help="Período YYYY-MM o YYYYMM.")
    group.add_argument("--yymm", help="Período histórico YYMM.")
    parser.add_argument(
        "--config",
        default=None,
        help="Ruta de config/cmg_extract.json.",
    )
    parser.add_argument(
        "--methodology-config",
        default=None,
        help=(
            "Ruta de config/calculation_methodology.json, conservada "
            "por trazabilidad."
        ),
    )
    parser.add_argument(
        "--contract-config",
        default=None,
        help=(
            "Perfil contractual TOML. Por defecto utiliza el contrato "
            "productivo configurado en el repositorio."
        ),
    )
    parser.add_argument(
        "--template",
        default=None,
        help="Override de la plantilla MA.",
    )
    parser.add_argument(
        "--mai-dir",
        default=None,
        help=(
            "Directorio alternativo con los CSV MAi Python, útil para "
            "pruebas sin reemplazar las salidas productivas."
        ),
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help=(
            "Directorio alternativo de salida para validaciones sin "
            "sobrescribir reportes productivos."
        ),
    )
    parser.add_argument(
        "--base-sheet",
        default="cmgYYMM_1h__BARRA",
        help="Hoja estructural histórica A:K.",
    )
    parser.add_argument(
        "--keep-base-sheet",
        action="store_true",
        help="Conserva la hoja base en el reporte final.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        help="DEBUG, INFO, WARNING o ERROR.",
    )
    return parser


def main() -> None:
    """Genera el reporte MA mensual."""

    args = build_arg_parser().parse_args()
    configure_logging(args.log_level)

    period = parse_period(args.yymm or args.periodo)
    repo_root = find_project_root(Path(__file__).resolve().parent)
    contract_path = (
        resolve_path(repo_root, args.contract_config)
        if args.contract_config
        else None
    )
    project = load_project_configuration(
        repo_root,
        contract_path=contract_path,
    )
    config_path = (
        Path(args.config).resolve()
        if args.config
        else (repo_root / "config" / "cmg_extract.json").resolve()
    )
    methodology_path = (
        Path(args.methodology_config).resolve()
        if args.methodology_config
        else (
            repo_root
            / "config"
            / "calculation_methodology.json"
        ).resolve()
    )
    config = load_json_object(config_path)
    methodology = load_json_object(methodology_path)

    paths = config.get("paths")
    paths_cfg = paths if isinstance(paths, Mapping) else {}
    processed_dir = resolve_path(
        repo_root,
        str(paths_cfg.get("processed_dir", "data/processed")),
    )
    reports_dir = resolve_path(
        repo_root,
        str(paths_cfg.get("reports_dir", "reports")),
    )
    template_path = resolve_path(
        repo_root,
        args.template
        or str(
            paths_cfg.get(
                "template_ma_path",
                "templates/ma/MA_Licitacion2025_02_template.xlsx",
            )
        ),
    )
    reference_root = execution_reference_root(
        repo_root,
        config_path.parent,
        processed_dir,
        reports_dir,
        template_path.parent,
    )

    if not template_path.exists():
        raise FileNotFoundError(
            f"No existe plantilla MA: {template_path}."
        )

    input_config = config.get("input")
    input_cfg = (
        input_config if isinstance(input_config, Mapping) else {}
    )
    delimiter = str(input_cfg.get("delimiter", ";"))
    encoding = str(input_cfg.get("encoding", "utf-8"))

    price_result = calculate_indexed_energy_price(
        project.contract,
        project.cpi_observations(),
        period,
    )
    mai_dir_override = (
        None
        if args.mai_dir is None
        else Path(args.mai_dir).resolve()
    )

    thresholds = [
        (label, float(value))
        for label, value in reversed(
            tuple(
                project.contract.thresholds
                .as_labelled_mapping()
                .items()
            )
        )
    ]

    output_dir = (
        Path(args.output_dir).resolve()
        if args.output_dir is not None
        else (reports_dir / "ma" / period.yyyymm).resolve()
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    output_xlsx = (
        output_dir
        / f"MA_Licitacion2025_02__{period.yymm}.xlsx"
    )
    output_manifest = (
        output_dir
        / f"MA_Licitacion2025_02__{period.yymm}__manifest.json"
    )

    workbook = load_workbook(template_path)
    configure_workbook_recalculation(workbook)
    set_report_month(workbook, period)
    synchronize_ma_template_copy(workbook, project, period)
    add_python_parameters_sheet(
        workbook,
        price_result=price_result,
        project=project,
    )

    loads: list[dict[str, object]] = []

    for offer_point in project.contract.offer_points:
        zone = offer_point.zone.value.lower()
        cmg_path = input_cmg_path(
            processed_dir=processed_dir,
            period=period,
            bar_name=offer_point.source_bar_name,
            tension_kv=offer_point.tension_kv,
            config=config,
        )
        mai_path = input_mai_path(
            processed_dir=processed_dir,
            period=period,
            zone=zone,
            config=config,
            mai_dir_override=mai_dir_override,
        )
        cmg_rows = read_csv_dicts(
            cmg_path,
            delimiter=delimiter,
            encoding=encoding,
        )
        mai_rows = read_csv_dicts(
            mai_path,
            delimiter=delimiter,
            encoding=encoding,
        )
        validate_input_alignment(
            cmg_rows,
            mai_rows,
            source_name=zone,
        )

        if project.contract.rounding.enabled:
            for row in mai_rows:
                expected_fields = {
                    "precio_energia_indexado_usd_mwh": price_result.price_energy_usd_mwh,
                    "limite_inferior_usd_mwh": project.contract.thresholds.lower_cap_usd_mwh,
                    "limite_activacion_inferior_usd_mwh": project.contract.thresholds.lower_trigger_usd_mwh,
                    "limite_activacion_superior_usd_mwh": project.contract.thresholds.upper_trigger_usd_mwh,
                    "limite_superior_usd_mwh": project.contract.thresholds.upper_cap_usd_mwh,
                }
                if any(as_decimal(row[field]) != expected for field, expected in expected_fields.items()):
                    raise DataContractError("El MA fuente usa precio o umbrales distintos al perfil numérico vigente.")

        sheet = create_sheet_from_base(
            workbook,
            base_sheet_name=args.base_sheet,
            new_sheet_name=cmg_path.stem,
        )
        populate_data_sheet(
            sheet,
            cmg_rows=cmg_rows,
            mai_rows=mai_rows,
            bar_name=offer_point.source_bar_name,
            tension_kv=offer_point.tension_kv,
        )
        add_chart(
            sheet,
            last_row=len(cmg_rows) + 1,
            thresholds=thresholds,
        )

        loads.append(
            {
                "zone": zone,
                "offer_point": offer_point.source_bar_name,
                "cmg": fingerprint_file(
                    cmg_path,
                    relative_to=reference_root,
                ).to_dict(),
                "mai": fingerprint_file(
                    mai_path,
                    relative_to=reference_root,
                ).to_dict(),
                "sheet": sheet.title,
                "rows": len(cmg_rows),
            }
        )

    if not args.keep_base_sheet:
        del workbook[args.base_sheet]

    workbook.save(output_xlsx)

    methodology_section = methodology.get("methodology")
    methodology_id = (
        str(methodology_section.get("methodology_id"))
        if isinstance(methodology_section, Mapping)
        else "ma_dvc_15min_valoriza_luego_agrega"
    )
    manifest = {
        "created_at_utc": utc_now_iso(),
        "period": period.iso,
        "yyyymm": period.yyyymm,
        "methodology_id": methodology_id,
        "calculation_engine": CALCULATION_ENGINE,
        "report_engine": REPORT_ENGINE,
        "excel_required_for_calculation": False,
        "excel_recalculation_required_for_report": False,
        "price_calculation": price_result.as_dict(),
        "contract_parameters": {
            "pmme_usd_mwh": str(
                project.contract.ma.pmme_usd_mwh
            ),
            "thresholds_usd_mwh": {
                key: str(value)
                for key, value in (
                    project.contract.thresholds
                    .as_labelled_mapping()
                    .items()
                )
            },
        },
        "template": fingerprint_file(
            template_path,
            relative_to=reference_root,
        ).to_dict(),
        "input_schema": {
            "schema_id": MAIntervalV2.schema_id,
            "schema_version": "2.0.0",
            "artifact_type": MAIntervalV2.artifact_type_value.value,
            "fields": list(MAIntervalV2.csv_fields()),
        },
        "inputs": loads,
        "output": fingerprint_file(
            output_xlsx,
            relative_to=reference_root,
        ).to_dict(),
    }
    write_json_atomic(output_manifest, manifest)

    LOGGER.info("Reporte MA: %s", output_xlsx)
    LOGGER.info("Manifest: %s", output_manifest)


if __name__ == "__main__":
    main()
