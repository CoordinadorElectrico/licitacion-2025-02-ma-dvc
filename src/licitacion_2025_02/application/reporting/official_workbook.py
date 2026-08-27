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

from ...domain.errors import DataContractError
from .workbook_style import (
    COUNT_NUMBER_FORMAT,
    DVC_DETAIL_NUMBER_FORMAT,
    ENERGY_DETAIL_NUMBER_FORMAT,
    PRICE_NUMBER_FORMAT,
    cell,
    configure_sheet_view,
    excel_value,
    set_widths,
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
CNE_SUMMARY_SHEET = "DVC_CNE_Resumen"
CNE_BLOCK_SHEET = "DVC_CNE_Bloques"
CNE_DISTRIBUTOR_SHEET = "DVC_CNE_Distrib"

MA_HEADERS = (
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

CNE_SUMMARY_HEADERS = (
    "concesionaria_id",
    "concesionaria_nombre",
    "codigo_contrato_cne",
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
    "codigo_contrato_cne",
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
    "codigos_contrato_cne",
    "suministradores",
    "bloques_incluidos",
    "energia_equivalente_z2_mwh",
    "energia_equivalente_z3_mwh",
    "energia_equivalente_total_mwh",
    "dvc_z2_usd",
    "dvc_z3_usd",
    "dvc_total_usd",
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
    }


def write_ma_interval_sheet(
    workbook: Workbook,
    *,
    zone: str,
    rows: Sequence[Mapping[str, str]],
    expected_intervals: int,
) -> tuple[str, int]:
    """Crea la hoja MA 15min y sus dos gráficos productivos."""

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
    sheet = workbook.create_sheet(name)
    configure_sheet_view(sheet)
    sheet.freeze_panes = "A2"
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
    }
    for index, source in enumerate(rows, start=1):
        row = _ma_display_row(index, source)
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
    set_widths(
        sheet,
        {
            1: 13,
            2: 18,
            3: 15,
            4: 12,
            5: 24,
            6: 10,
            7: 24,
            8: 13,
            9: 18,
            10: 25,
            11: 18,
            12: 18,
            13: 24,
            14: 18,
        },
    )

    categories = Reference(sheet, min_col=1, min_row=2, max_row=len(rows) + 1)
    price_chart = LineChart()
    price_chart.title = f"CMg, PCi y precio indexado — {normalized_zone}"
    price_chart.y_axis.title = "US$/MWh"
    price_chart.x_axis.title = "Intervalo 15min"
    price_chart.height = 10
    price_chart.width = 22
    price_chart.add_data(
        Reference(sheet, min_col=9, max_col=11, min_row=1, max_row=len(rows) + 1),
        titles_from_data=True,
    )
    price_chart.set_categories(categories)
    sheet.add_chart(price_chart, "P2")

    ma_chart = LineChart()
    ma_chart.title = f"Mecanismo de Ajuste de Precios — {normalized_zone}"
    ma_chart.y_axis.title = "MA [US$/MWh]"
    ma_chart.x_axis.title = "Intervalo 15min"
    ma_chart.height = 10
    ma_chart.width = 22
    ma_chart.add_data(
        Reference(sheet, min_col=12, min_row=1, max_row=len(rows) + 1),
        titles_from_data=True,
    )
    ma_chart.set_categories(categories)
    sheet.add_chart(ma_chart, "P22")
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
                "codigo_contrato_cne": code,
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
        item["codes"].add(str(row["codigo_contrato_cne"]))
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
                "codigos_contrato_cne": ",".join(sorted(values["codes"])),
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


def write_cne_sheets(
    workbook: Workbook,
    *,
    summary_rows: Sequence[Mapping[str, object]],
    block_rows: Sequence[Mapping[str, object]],
    distributor_rows: Sequence[Mapping[str, object]],
) -> dict[str, int]:
    """Incorpora resumen CNE, trazabilidad SUM_/bloque y total por distribuidora."""

    counts: dict[str, int] = {}
    for name, headers, rows, widths in (
        (
            CNE_SUMMARY_SHEET,
            CNE_SUMMARY_HEADERS,
            summary_rows,
            {1: 20, 2: 28, 3: 54, 4: 34, 5: 22, 6: 22, 7: 24, 8: 20, 9: 20, 10: 22, 11: 18, 12: 45},
        ),
        (
            CNE_BLOCK_SHEET,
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
                10: 54,
                11: 24,
                12: 34,
                13: 24,
                14: 22,
                15: 16,
            },
        ),
        (
            CNE_DISTRIBUTOR_SHEET,
            CNE_DISTRIBUTOR_HEADERS,
            distributor_rows,
            {
                1: 20,
                2: 28,
                3: 22,
                4: 45,
                5: 70,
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


def configure_workbook_views(workbook: Workbook) -> None:
    sheets = getattr(workbook, "_sheets", workbook.worksheets)
    for sheet in sheets:
        configure_sheet_view(sheet)
