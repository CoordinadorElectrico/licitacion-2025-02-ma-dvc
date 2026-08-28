"""Builders especializados de las hojas productivas MA y DVC CNE."""

from __future__ import annotations

import csv
from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, TypedDict

from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.utils import get_column_letter

from ...domain.errors import DataContractError
from .workbook_style import (
    COUNT_NUMBER_FORMAT,
    DVC_DETAIL_NUMBER_FORMAT,
    ENERGY_DETAIL_NUMBER_FORMAT,
    PRICE_NUMBER_FORMAT,
    AutoWidthTracker,
    cell,
    configure_sheet_view,
    excel_value,
    styled_row,
    write_table_sheet,
)

_DELIMITER = ";"


class _CneBlockAccumulator(TypedDict):
    energia_equivalente_mwh: Decimal
    dvc_usd: Decimal
    filas_detalle: int


type _CneBlockKey = tuple[
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
    str,
]
MA_SHEET_BY_ZONE = {"Z2": "MA_15min_Z2", "Z3": "MA_15min_Z3"}
CONTRACT_SUMMARY_SHEET = "DVC_Contratos"
CONTRACT_BLOCK_SHEET = "DVC_Bloques"
DISTRIBUTOR_SUMMARY_SHEET = "DVC_Distribuidoras"
CODE_NORMALIZATION_SHEET = "Normalizacion_Codigos"
# Alias internos para no romper importaciones de versiones anteriores.
CNE_SUMMARY_SHEET = CONTRACT_SUMMARY_SHEET
CNE_BLOCK_SHEET = CONTRACT_BLOCK_SHEET
CNE_DISTRIBUTOR_SHEET = DISTRIBUTOR_SUMMARY_SHEET

MA_VISIBLE_HEADERS = (
    "N° intervalo",
    "Fecha operacional",
    "Hora operacional",
    "Cuarto hora",
    "Intervalo operacional",
    "Zona",
    "Punto de oferta",
    "Tensión [kV]",
    "CMg [US$/MWh]",
    "Precio indexado [US$/MWh]",
    "PCi [US$/MWh]",
    "MA [US$/MWh]",
    "Banda MA",
    "PMMe [US$/MWh]",
)
MA_HELPER_HEADERS = (
    "Límite 0,3 PMMe",
    "Activación 0,5 PMMe",
    "Activación 1,5 PMMe",
    "Límite 1,7 PMMe",
)
MA_HEADERS = MA_VISIBLE_HEADERS + MA_HELPER_HEADERS

CNE_SUMMARY_HEADERS = (
    "concesionaria_id",
    "concesionaria_nombre",
    "codigo_contrato",
    "suministrador",
    "energia_equivalente_z2_mwh",
    "energia_equivalente_z3_mwh",
    "energia_equivalente_total_mwh",
    "dvc_z2_usd",
    "dvc_z3_usd",
    "dvc_total_usd",
    "bloques_incluidos",
    "nombres_cortos",
)

CNE_BLOCK_HEADERS = (
    "concesionaria_id",
    "concesionaria_nombre",
    "distribuidora_id",
    "grupo_balance_id",
    "grupo_balance_fuente",
    "nombre_corto",
    "bloque_id",
    "zona",
    "metodo_asignacion",
    "codigo_contrato",
    "suministrador_id",
    "suministrador",
    "energia_equivalente_mwh",
    "dvc_usd",
    "filas_detalle",
)

CNE_DISTRIBUTOR_HEADERS = (
    "concesionaria_id",
    "concesionaria_nombre",
    "distribuidora_id",
    "grupos_balance",
    "codigos_contrato",
    "suministradores",
    "bloques_incluidos",
    "energia_equivalente_z2_mwh",
    "energia_equivalente_z3_mwh",
    "energia_equivalente_total_mwh",
    "dvc_z2_usd",
    "dvc_z3_usd",
    "dvc_total_usd",
)

CODE_NORMALIZATION_HEADERS = (
    "codigo_origen",
    "suministrador_origen",
    "codigo_normalizado",
    "suministrador_normalizado",
    "zona",
    "distribuidora",
    "estado",
    "motivos",
    "filas_fuente",
    "energia_fuente_kwh",
    "grupos_balance",
    "nombres_cortos",
)


def _decimal(value: object) -> Decimal:
    text = str(value or "").strip().replace(" ", "").replace(",", ".")
    if not text:
        return Decimal("0")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise DataContractError(f"Valor decimal inválido en reporte oficial: {value!r}.") from exc


def read_csv_rows(path: Path) -> Iterator[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=_DELIMITER)
        if reader.fieldnames is None:
            raise DataContractError(f"CSV sin encabezado: {path}.")
        for row in reader:
            yield {str(key): str(value or "") for key, value in row.items()}


def expected_ma_intervals(
    ma_summary: Mapping[str, Any],
    dvc_summary: Mapping[str, Any],
    zone: str,
) -> int:
    calendar = ma_summary.get("operational_calendar")
    if isinstance(calendar, Mapping):
        profile = calendar.get("expected_month_profile")
        if isinstance(profile, Mapping):
            value = profile.get("expected_15min_intervals_per_zone")
            if value not in {None, ""}:
                return int(value)
    metrics = dvc_summary.get("metrics")
    if isinstance(metrics, Mapping):
        value = metrics.get(f"operational_intervals_{zone.casefold()}")
        if value not in {None, ""}:
            return int(value)
    raise DataContractError(
        "No existe conteo esperado de intervalos MA en operational_calendar ni DVC metrics."
    )


def _ma_display_row(index: int, row: Mapping[str, str]) -> dict[str, object]:
    return {
        "N° intervalo": index,
        "Fecha operacional": row.get("fecha_operacional", ""),
        "Hora operacional": row.get("hora_operacional", ""),
        "Cuarto hora": row.get("cuarto_hora", ""),
        "Intervalo operacional": row.get("intervalo_operacional", ""),
        "Zona": row.get("zona", ""),
        "Punto de oferta": row.get("barra_oferta", ""),
        "Tensión [kV]": row.get("tension_oferta_kv", ""),
        "CMg [US$/MWh]": row.get("cmg_usd_mwh", ""),
        "Precio indexado [US$/MWh]": row.get("precio_energia_indexado_usd_mwh", ""),
        "PCi [US$/MWh]": row.get("pci_usd_mwh", ""),
        "MA [US$/MWh]": row.get("mai_usd_mwh", ""),
        "Banda MA": row.get("banda_ma", ""),
        "PMMe [US$/MWh]": row.get("pmme_usd_mwh", ""),
        "Límite 0,3 PMMe": row.get("limite_inferior_usd_mwh", ""),
        "Activación 0,5 PMMe": row.get("limite_activacion_inferior_usd_mwh", ""),
        "Activación 1,5 PMMe": row.get("limite_activacion_superior_usd_mwh", ""),
        "Límite 1,7 PMMe": row.get("limite_superior_usd_mwh", ""),
    }


def _style_chart_series(series: Any, color: str, *, dash: str | None = None) -> None:
    line = series.graphicalProperties.line
    line.solidFill = color
    line.width = 19050
    if dash is not None:
        line.prstDash = dash
    series.marker.symbol = "none"


def write_ma_interval_sheet(
    workbook: Workbook,
    *,
    zone: str,
    rows: Sequence[Mapping[str, str]],
    expected_intervals: int,
) -> tuple[str, int]:
    """Crea la hoja MA 15min con bandas contractuales y gráficos profesionales."""

    normalized_zone = zone.upper()
    if normalized_zone not in MA_SHEET_BY_ZONE:
        raise ValueError(f"Zona MA no soportada: {zone}.")
    if len(rows) != expected_intervals:
        raise DataContractError(
            f"MA {normalized_zone} incompleto: filas={len(rows)}, esperadas={expected_intervals}."
        )
    if any(str(row.get("zona", "")).upper() != normalized_zone for row in rows):
        raise DataContractError(f"La hoja MA {normalized_zone} recibió filas de otra zona.")

    name = MA_SHEET_BY_ZONE[normalized_zone]
    display_rows = [_ma_display_row(index, source) for index, source in enumerate(rows, start=1)]
    tracker = AutoWidthTracker()
    tracker.observe(MA_VISIBLE_HEADERS)
    for row in display_rows:
        tracker.observe([row[header] for header in MA_VISIBLE_HEADERS])

    sheet = workbook.create_sheet(name)
    configure_sheet_view(sheet)
    sheet.freeze_panes = "A2"
    tracker.apply(
        sheet,
        minimums={1: 13, 2: 18, 5: 24, 7: 24, 9: 18, 10: 25, 11: 18, 12: 18, 13: 24, 14: 18},
        maximum=38,
    )
    for column in (15, 16, 17, 18):
        sheet.column_dimensions[get_column_letter(column)].hidden = True
        sheet.column_dimensions[get_column_letter(column)].width = 14
    sheet.append(styled_row(sheet, MA_HEADERS, style="header"))
    formats = {
        "N° intervalo": COUNT_NUMBER_FORMAT,
        "Hora operacional": COUNT_NUMBER_FORMAT,
        "Cuarto hora": COUNT_NUMBER_FORMAT,
        "Tensión [kV]": COUNT_NUMBER_FORMAT,
        "CMg [US$/MWh]": PRICE_NUMBER_FORMAT,
        "Precio indexado [US$/MWh]": PRICE_NUMBER_FORMAT,
        "PCi [US$/MWh]": PRICE_NUMBER_FORMAT,
        "MA [US$/MWh]": PRICE_NUMBER_FORMAT,
        "PMMe [US$/MWh]": PRICE_NUMBER_FORMAT,
        **{header: PRICE_NUMBER_FORMAT for header in MA_HELPER_HEADERS},
    }
    for row in display_rows:
        sheet.append(
            [
                cell(
                    sheet,
                    excel_value(row[header]),
                    number_format=formats.get(header),
                )
                for header in MA_HEADERS
            ]
        )
    sheet.auto_filter.ref = f"A1:N{len(rows) + 1}"

    categories = Reference(sheet, min_col=1, min_row=2, max_row=len(rows) + 1)
    price_chart = LineChart()
    price_chart.title = f"CMg, PCi, precio indexado y bandas de aplicación — {normalized_zone}"
    price_chart.y_axis.title = "US$/MWh"
    price_chart.x_axis.title = "Intervalo 15min"
    price_chart.height = 13
    price_chart.width = 30
    if price_chart.legend is not None:
        price_chart.legend.position = "b"
    price_chart.add_data(
        Reference(sheet, min_col=9, max_col=11, min_row=1, max_row=len(rows) + 1),
        titles_from_data=True,
    )
    price_chart.add_data(
        Reference(sheet, min_col=15, max_col=18, min_row=1, max_row=len(rows) + 1),
        titles_from_data=True,
    )
    price_chart.set_categories(categories)
    colors = ("1F4E78", "70AD47", "ED7D31", "7F8C8D", "5B9BD5", "A5A5A5", "C00000")
    for index, series in enumerate(price_chart.series):
        _style_chart_series(
            series,
            colors[index],
            dash="dash" if index >= 3 else None,
        )
    price_chart.height = 13
    price_chart.width = 30
    sheet.add_chart(price_chart, "T2")

    ma_chart = LineChart()
    ma_chart.title = f"Mecanismo de Ajuste de Precios — {normalized_zone}"
    ma_chart.y_axis.title = "MA [US$/MWh]"
    ma_chart.x_axis.title = "Intervalo 15min"
    ma_chart.height = 11
    ma_chart.width = 30
    ma_chart.legend = None
    ma_chart.add_data(
        Reference(sheet, min_col=12, min_row=1, max_row=len(rows) + 1),
        titles_from_data=True,
    )
    ma_chart.set_categories(categories)
    _style_chart_series(ma_chart.series[0], "C00000")
    ma_chart.height = 11
    ma_chart.width = 30
    sheet.add_chart(ma_chart, "T30")
    return name, len(rows)


def aggregate_cne_block_rows(path: Path) -> list[dict[str, object]]:
    """Agrega el detalle CNE después de la valorización, preservando bloque y SUM_."""

    groups: dict[_CneBlockKey, _CneBlockAccumulator] = {}
    for row in read_csv_rows(path):
        key = (
            row["concesionaria_id"],
            row["concesionaria_nombre"],
            row["distribuidora_id"],
            row["grupo_balance_id"],
            row["grupo_balance_fuente"],
            row["nombre_corto"],
            row["bloque_id"],
            row["zona"],
            row["metodo_asignacion"],
            row["codigo_contrato_cne"],
            row["suministrador_id"],
            row["suministrador_nombre_fuente"],
        )
        item = groups.setdefault(
            key,
            {
                "energia_equivalente_mwh": Decimal("0"),
                "dvc_usd": Decimal("0"),
                "filas_detalle": 0,
            },
        )
        item["energia_equivalente_mwh"] = item["energia_equivalente_mwh"] + _decimal(
            row["energia_equivalente_mwh"]
        )
        item["dvc_usd"] = item["dvc_usd"] + _decimal(row["dvc_usd"])
        item["filas_detalle"] = int(item["filas_detalle"]) + 1

    output: list[dict[str, object]] = []
    for group_key, values in sorted(groups.items()):
        (
            concession_id,
            concession_name,
            distributor_id,
            balance_id,
            balance_source,
            short_name,
            block,
            zone,
            method,
            code,
            supplier_id,
            supplier_name,
        ) = group_key
        output.append(
            {
                "concesionaria_id": concession_id,
                "concesionaria_nombre": concession_name,
                "distribuidora_id": distributor_id,
                "grupo_balance_id": balance_id,
                "grupo_balance_fuente": balance_source,
                "nombre_corto": short_name,
                "bloque_id": block,
                "zona": zone,
                "metodo_asignacion": method,
                "codigo_contrato": code,
                "suministrador_id": supplier_id,
                "suministrador": supplier_name,
                "energia_equivalente_mwh": values["energia_equivalente_mwh"],
                "dvc_usd": values["dvc_usd"],
                "filas_detalle": values["filas_detalle"],
            }
        )
    return output


def aggregate_distributor_rows(
    block_rows: Sequence[Mapping[str, object]],
) -> list[dict[str, object]]:
    """Suma A/B/C y contratos al nivel concesionaria/distribuidora, solo al final."""

    groups: dict[tuple[str, str, str], dict[str, Any]] = defaultdict(
        lambda: {
            "energy_z2": Decimal("0"),
            "energy_z3": Decimal("0"),
            "dvc_z2": Decimal("0"),
            "dvc_z3": Decimal("0"),
            "balance_groups": set(),
            "codes": set(),
            "suppliers": set(),
            "blocks": set(),
        }
    )
    for row in block_rows:
        key = (
            str(row["concesionaria_id"]),
            str(row["concesionaria_nombre"]),
            str(row["distribuidora_id"]),
        )
        item = groups[key]
        suffix = str(row["zona"]).casefold()
        if suffix not in {"z2", "z3"}:
            raise DataContractError(f"Zona CNE inválida en reporte: {row['zona']!r}.")
        item[f"energy_{suffix}"] += _decimal(row["energia_equivalente_mwh"])
        item[f"dvc_{suffix}"] += _decimal(row["dvc_usd"])
        item["balance_groups"].add(str(row["grupo_balance_id"]))
        item["codes"].add(str(row.get("codigo_contrato", row.get("codigo_contrato_cne", ""))))
        item["suppliers"].add(str(row["suministrador"]))
        item["blocks"].add(str(row["bloque_id"]))

    output: list[dict[str, object]] = []
    for key, values in sorted(groups.items()):
        concession_id, concession_name, distributor_id = key
        energy_z2 = values["energy_z2"]
        energy_z3 = values["energy_z3"]
        dvc_z2 = values["dvc_z2"]
        dvc_z3 = values["dvc_z3"]
        output.append(
            {
                "concesionaria_id": concession_id,
                "concesionaria_nombre": concession_name,
                "distribuidora_id": distributor_id,
                "grupos_balance": ",".join(sorted(values["balance_groups"])),
                "codigos_contrato": ",".join(sorted(values["codes"])),
                "suministradores": ",".join(sorted(values["suppliers"])),
                "bloques_incluidos": ",".join(sorted(values["blocks"])),
                "energia_equivalente_z2_mwh": energy_z2,
                "energia_equivalente_z3_mwh": energy_z3,
                "energia_equivalente_total_mwh": energy_z2 + energy_z3,
                "dvc_z2_usd": dvc_z2,
                "dvc_z3_usd": dvc_z3,
                "dvc_total_usd": dvc_z2 + dvc_z3,
            }
        )
    return output


def contract_summary_display_rows(
    rows: Sequence[Mapping[str, object]],
) -> list[dict[str, object]]:
    return [
        {
            **dict(row),
            "codigo_contrato": row.get("codigo_contrato_cne", row.get("codigo_contrato", "")),
        }
        for row in rows
    ]


def normalization_display_rows(
    mappings: Sequence[Mapping[str, object]],
) -> list[dict[str, object]]:
    output: list[dict[str, object]] = []
    for mapping in mappings:
        row = dict(mapping)
        reasons = row.get("motivos", "")
        groups = row.get("grupos_balance", "")
        owners = row.get("nombres_cortos", "")
        row["motivos"] = (
            ", ".join(str(item) for item in reasons) if isinstance(reasons, list) else reasons
        )
        row["grupos_balance"] = (
            ", ".join(str(item) for item in groups) if isinstance(groups, list) else groups
        )
        row["nombres_cortos"] = (
            ", ".join(str(item) for item in owners) if isinstance(owners, list) else owners
        )
        output.append(row)
    return output


def _cne_formats(headers: Sequence[str]) -> dict[str, str]:
    output: dict[str, str] = {}
    for header in headers:
        if header.startswith("energia_"):
            output[header] = ENERGY_DETAIL_NUMBER_FORMAT
        elif header.startswith("dvc_") or header == "dvc_usd":
            output[header] = DVC_DETAIL_NUMBER_FORMAT
        elif header == "filas_detalle":
            output[header] = COUNT_NUMBER_FORMAT
    return output


def validate_cne_totals(
    summary_rows: Sequence[Mapping[str, object]],
    dvc_metrics: Mapping[str, Any],
    reconciliation: Mapping[str, Any],
) -> dict[str, str]:
    """Exige conciliación exacta entre resumen CNE, DVC agregado y artefacto v2."""

    issues = reconciliation.get("issues")
    if reconciliation.get("status") != "PASS" or (isinstance(issues, Sequence) and issues):
        raise DataContractError(
            "La conciliación contractual CNE fuente no está en PASS: "
            f"status={reconciliation.get('status')}; issues={issues}."
        )
    summary_energy = sum(
        (_decimal(row.get("energia_equivalente_total_mwh")) for row in summary_rows),
        Decimal("0"),
    )
    summary_dvc = sum(
        (_decimal(row.get("dvc_total_usd")) for row in summary_rows),
        Decimal("0"),
    )
    expected_energy = _decimal(dvc_metrics.get("energia_eq_total_mwh"))
    expected_dvc = _decimal(dvc_metrics.get("DVC_total_usd"))
    tolerance = Decimal("1e-9")
    if abs(summary_energy - expected_energy) > tolerance:
        raise DataContractError(
            "El resumen CNE no concilia energía con el DVC agregado: "
            f"cne={summary_energy}; agregado={expected_energy}."
        )
    if abs(summary_dvc - expected_dvc) > tolerance:
        raise DataContractError(
            "El resumen CNE no concilia DVC con el agregado: "
            f"cne={summary_dvc}; agregado={expected_dvc}."
        )
    return {
        "energia_equivalente_total_mwh": str(summary_energy),
        "dvc_total_usd": str(summary_dvc),
        "status": "PASS",
    }


def write_contract_summary_sheet(
    workbook: Workbook,
    *,
    summary_rows: Sequence[Mapping[str, object]],
) -> tuple[str, int]:
    return write_table_sheet(
        workbook,
        CONTRACT_SUMMARY_SHEET,
        CNE_SUMMARY_HEADERS,
        contract_summary_display_rows(summary_rows),
        widths={
            1: 20,
            2: 28,
            3: 58,
            4: 34,
            5: 22,
            6: 22,
            7: 24,
            8: 20,
            9: 20,
            10: 22,
            11: 18,
            12: 45,
        },
        number_formats=_cne_formats(CNE_SUMMARY_HEADERS),
    )


def write_contract_trace_sheets(
    workbook: Workbook,
    *,
    block_rows: Sequence[Mapping[str, object]],
    distributor_rows: Sequence[Mapping[str, object]],
) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name, headers, rows, widths in (
        (
            CONTRACT_BLOCK_SHEET,
            CNE_BLOCK_HEADERS,
            block_rows,
            {
                1: 20,
                2: 28,
                3: 22,
                4: 28,
                5: 32,
                6: 32,
                7: 12,
                8: 10,
                9: 20,
                10: 58,
                11: 24,
                12: 34,
                13: 24,
                14: 22,
                15: 16,
            },
        ),
        (
            DISTRIBUTOR_SUMMARY_SHEET,
            CNE_DISTRIBUTOR_HEADERS,
            distributor_rows,
            {
                1: 20,
                2: 28,
                3: 22,
                4: 45,
                5: 72,
                6: 50,
                7: 18,
                8: 22,
                9: 22,
                10: 24,
                11: 20,
                12: 20,
                13: 22,
            },
        ),
    ):
        _, count = write_table_sheet(
            workbook,
            name,
            headers,
            rows,
            widths=widths,
            number_formats=_cne_formats(headers),
        )
        counts[name] = count
    return counts


def write_code_normalization_sheet(
    workbook: Workbook,
    *,
    mappings: Sequence[Mapping[str, object]],
) -> tuple[str, int]:
    return write_table_sheet(
        workbook,
        CODE_NORMALIZATION_SHEET,
        CODE_NORMALIZATION_HEADERS,
        normalization_display_rows(mappings),
        widths={
            1: 62,
            2: 34,
            3: 72,
            4: 34,
            5: 10,
            6: 24,
            7: 16,
            8: 48,
            9: 14,
            10: 22,
            11: 46,
            12: 48,
        },
        number_formats={
            "filas_fuente": COUNT_NUMBER_FORMAT,
            "energia_fuente_kwh": ENERGY_DETAIL_NUMBER_FORMAT,
        },
    )


def write_cne_sheets(
    workbook: Workbook,
    *,
    summary_rows: Sequence[Mapping[str, object]],
    block_rows: Sequence[Mapping[str, object]],
    distributor_rows: Sequence[Mapping[str, object]],
) -> dict[str, int]:
    """Compatibilidad interna; las hojas productivas usan nombres genéricos."""

    name, count = write_contract_summary_sheet(workbook, summary_rows=summary_rows)
    counts = {name: count}
    counts.update(
        write_contract_trace_sheets(
            workbook,
            block_rows=block_rows,
            distributor_rows=distributor_rows,
        )
    )
    return counts


def configure_workbook_views(workbook: Workbook) -> None:
    sheets = getattr(workbook, "_sheets", workbook.worksheets)
    for sheet in sheets:
        configure_sheet_view(sheet)
