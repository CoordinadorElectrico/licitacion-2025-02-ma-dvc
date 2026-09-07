"""Informe oficial mensual construido exclusivamente desde una publicación inmutable."""

from __future__ import annotations

import csv
import json
import re
import tomllib
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, cast

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..domain.canonical_contract_codes import CANONICAL_CONTRACT_CODES, POLICY_ID
from ..domain.errors import DataContractError
from ..domain.rounding import ROUNDING_NOTE, ParameterRoundingPolicy
from ..domain.runs import PublicationRecord, RunManifest
from ..domain.validation import ValidationReport
from ..infrastructure.config import write_json_atomic
from ..infrastructure.package_io import canonicalize_zip_container
from .reporting import (
    CONTRACT_BLOCK_SHEET,
    DISTRIBUTOR_SUMMARY_SHEET,
    DVC_NUMBER_FORMAT,
    ENERGY_NUMBER_FORMAT,
    HOURS_NUMBER_FORMAT,
    AutoWidthTracker,
    aggregate_cne_block_rows,
    aggregate_distributor_rows,
    configure_sheet_view,
    configure_workbook_views,
    expected_ma_intervals,
    read_csv_rows,
    validate_cne_totals,
    write_code_normalization_sheet,
    write_contract_summary_sheet,
    write_contract_trace_sheets,
    write_ma_interval_sheet,
)
from .reporting.official_workbook_validation import require_official_workbook
from .reporting.rounding_presentation import (
    has_parameter_rounding,
    parameter_cell_format,
    parameter_number_format,
)

_DELIMITER = ";"
_MAX_DETAIL_ROWS = 1_000_000
_BLUE = "163A5F"
_TEAL = "0F6B78"
_LIGHT_BLUE = "DCEAF7"
_LIGHT_TEAL = "DDEFF0"
_LIGHT_GREY = "EEF2F5"
_DARK = "1F2933"
_WHITE = "FFFFFF"
_GREEN = "E2F0D9"
_AMBER = "FFF2CC"
_RED = "FCE4D6"
_THIN_GREY = Side(style="thin", color="CAD2D9")
_ABSOLUTE_PATH = re.compile(r"(?i)^(?:[a-z]:[\\/]|/)")
DVC_INTERPRETATION_NOTE = (
    "La Diferencia de Valorización del Contrato (DVC) corresponde al efecto económico "
    "neto resultante de la aplicación del Mecanismo de Ajuste (MA) sobre el precio de "
    "energía indexado del Contrato. El MA se activa cuando el costo marginal en el Punto "
    "de Oferta se ubica fuera de la banda central definida respecto de la componente de "
    "energía del Precio Medio de Mercado (PMMe), determinando una diferencia respecto del "
    "precio indexado del Contrato. En consecuencia, un DVC positivo representa una mayor "
    "valorización neta del Contrato, a favor del Suministrador, mientras que un DVC negativo "
    "representa una menor valorización neta del Contrato respecto de su precio indexado."
)


def _sanitize_external(value: object) -> object:
    """Elimina rutas locales de estructuras destinadas al paquete externo."""

    if isinstance(value, Mapping):
        return {str(key): _sanitize_external(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_external(item) for item in value]
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, Path):
        return value.name if value.is_absolute() else value.as_posix()
    if isinstance(value, str) and _ABSOLUTE_PATH.match(value.strip()):
        return Path(value.replace("\\", "/")).name or "<ruta-local-omitida>"
    return value


@dataclass(frozen=True, slots=True)
class OfficialReportSources:
    publication_dir: Path
    run_manifest: Path
    publication_manifest: Path
    ma_z2: Path
    ma_z3: Path
    ma_summary: Path
    assigned_z2: Path
    assigned_z3: Path
    allocation_factors: Path
    contract_portions_manifest: Path
    reference_factors: Path
    losses: Path
    dvc_interval: Path
    dvc_hour: Path
    dvc_summary: Path
    dvc_contract_interval: Path
    dvc_contract_summary_csv: Path
    dvc_contract_summary_json: Path
    dvc_contract_reconciliation: Path
    validation_report: Path
    contract: Path
    tender: Path
    methodology: Path
    modulation: Path


@dataclass(frozen=True, slots=True)
class OfficialReportResult:
    workbook: Path
    ma_hourly_csv: Path
    regulated_energy_csv: Path
    equivalent_energy_csv: Path
    cne_distributor_csv: Path
    parameters_json: Path
    controls_json: Path
    code_normalization_json: Path
    presentation_validation_json: Path
    workbook_sheet_names: tuple[str, ...]
    row_counts: dict[str, int]
    economic_summary: dict[str, Any]
    methodology_summary: dict[str, Any]
    units: dict[str, str]
    sign_convention: dict[str, str]


def _single(root: Path, name: str) -> Path:
    matches = sorted(path for path in root.rglob(name) if path.is_file())
    if len(matches) != 1:
        raise DataContractError(
            f"Se esperaba exactamente un {name!r} en la publicación; encontrados={len(matches)}."
        )
    return matches[0]


def _published_path(root: Path, relative: str) -> Path:
    path = root / Path(*relative.split("/"))
    if not path.is_file():
        raise DataContractError(f"Falta artefacto publicado requerido: {relative}.")
    return path


def _load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise DataContractError(f"JSON raíz no es objeto: {path}.")
    return payload


def _validated_code_normalization(payload: Mapping[str, Any]) -> dict[str, Any]:
    normalization = payload.get("normalization")
    if not isinstance(normalization, Mapping):
        raise DataContractError(
            "El manifest de porciones no contiene evidencia de normalización de códigos."
        )
    result = dict(normalization)
    issues: list[str] = []
    if result.get("status") != "PASS":
        issues.append(f"status={result.get('status')}")
    if result.get("policy_id") != POLICY_ID:
        issues.append(f"policy_id={result.get('policy_id')}")
    if int(result.get("whitelist_count", 0)) != len(CANONICAL_CONTRACT_CODES):
        issues.append(f"whitelist_count={result.get('whitelist_count')}")
    if int(result.get("requires_review_rows", -1)) != 0:
        issues.append(f"requires_review_rows={result.get('requires_review_rows')}")
    observed = {str(item) for item in result.get("canonical_codes_observed", [])}
    unexpected = sorted(observed - CANONICAL_CONTRACT_CODES)
    if unexpected:
        issues.append(f"codigos_fuera_whitelist={unexpected}")
    mappings = result.get("mappings")
    if not isinstance(mappings, list) or not mappings:
        issues.append("mappings_vacio")
    if issues:
        raise DataContractError(
            "La evidencia de normalización contractual no es publicable: " + "; ".join(issues)
        )
    return result


def discover_official_report_sources(
    publication_dir: Path,
    period: str,
) -> OfficialReportSources:
    """Descubre artefactos canónicos dentro de ``runs/_published``."""

    root = publication_dir.resolve()
    if "_published" not in {part.casefold() for part in root.parts}:
        raise DataContractError("El informe oficial solo puede construirse desde runs/_published.")
    yyyymm = re.sub(r"[^0-9]", "", period)
    if len(yyyymm) != 6:
        raise ValueError("El período debe usar YYYYMM o YYYY-MM.")
    dvc_summary = _single(root, f"dvc_resumen__{yyyymm}.json")
    dvc_payload = _load_json(dvc_summary)
    modulation_reference = (
        dvc_payload.get("references", {}).get("modulation", {})
        if isinstance(dvc_payload.get("references"), dict)
        else {}
    )
    modulation_name = Path(str(modulation_reference.get("path", ""))).name
    if not modulation_name:
        raise DataContractError("El resumen DVC no identifica el dataset de modulación utilizado.")
    return OfficialReportSources(
        publication_dir=root,
        run_manifest=_single(root, "run_manifest.json"),
        publication_manifest=_single(root, "publication_manifest.json"),
        ma_z2=_single(root, f"mai_15min__z2__{yyyymm}.csv"),
        ma_z3=_single(root, f"mai_15min__z3__{yyyymm}.csv"),
        ma_summary=_single(root, f"mai_15min__{yyyymm}__resumen.json"),
        assigned_z2=_single(root, f"retiros_asignados_15min__z2__{yyyymm}.csv"),
        assigned_z3=_single(root, f"retiros_asignados_15min__z3__{yyyymm}.csv"),
        allocation_factors=_single(root, f"factores_asignacion_dx__{yyyymm}.csv"),
        contract_portions_manifest=_single(
            root, f"porciones_contractuales_cne__{yyyymm}__manifest.json"
        ),
        reference_factors=_single(
            root,
            f"fr_normalizados__{yyyymm[:4]}S{1 if int(yyyymm[4:]) <= 6 else 2}.csv",
        ),
        losses=_single(root, f"factores_perdidas__{yyyymm}.csv"),
        dvc_interval=_single(root, f"dvc_15min__{yyyymm}.csv"),
        dvc_hour=_single(root, f"dvc_horario__{yyyymm}.csv"),
        dvc_summary=dvc_summary,
        dvc_contract_interval=_single(root, f"dvc_cne_15min__{yyyymm}.csv"),
        dvc_contract_summary_csv=_single(root, f"dvc_cne_resumen__{yyyymm}.csv"),
        dvc_contract_summary_json=_single(root, f"dvc_cne_resumen__{yyyymm}.json"),
        dvc_contract_reconciliation=_single(root, f"dvc_cne_conciliacion__{yyyymm}.json"),
        validation_report=_single(root, "validation_report.json"),
        contract=_published_path(
            root,
            "inputs/effective/config/contracts/contract.toml",
        ),
        tender=_published_path(root, "inputs/effective/config/tenders/tender.toml"),
        methodology=_published_path(
            root, "inputs/effective/config/workflow/calculation_methodology.json"
        ),
        modulation=_single(root, modulation_name),
    )


def _decimal(value: object, *, default: Decimal = Decimal("0")) -> Decimal:
    text = str(value or "").strip().replace(" ", "").replace(",", ".")
    if not text:
        return default
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise DataContractError(f"Valor decimal inválido: {value!r}.") from exc


def _number(value: object) -> object:
    text = str(value or "").strip()
    if not text:
        return None
    normalized = text.replace(" ", "").replace(",", ".")
    try:
        return float(Decimal(normalized))
    except InvalidOperation:
        return text


def _read_csv(path: Path) -> Iterator[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=_DELIMITER)
        if reader.fieldnames is None:
            raise DataContractError(f"CSV sin encabezado: {path}.")
        for row in reader:
            yield {str(key): str(value or "") for key, value in row.items()}


def _write_csv(
    path: Path,
    fieldnames: Sequence[str],
    rows: Iterable[Mapping[str, object]],
) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, delimiter=_DELIMITER)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})
            count += 1
    return count


def _aggregate_ma_hourly(
    paths: Sequence[Path],
) -> tuple[list[dict[str, object]], Counter[str]]:
    groups: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    band_counts: Counter[str] = Counter()
    for path in paths:
        for row in _read_csv(path):
            key = (
                row["zona"],
                row["fecha_operacional"],
                row["hora_operacional"],
                row["hora_mes_operacional"],
            )
            group = groups.setdefault(
                key,
                {
                    "periodo": row["periodo"],
                    "fecha_operacional": row["fecha_operacional"],
                    "hora_operacional": row["hora_operacional"],
                    "hora_mes_operacional": row["hora_mes_operacional"],
                    "zona": row["zona"],
                    "barra_oferta": row["barra_oferta"],
                    "tension_oferta_kv": row["tension_oferta_kv"],
                    "intervalos": 0,
                    "cmg": Decimal("0"),
                    "pci": Decimal("0"),
                    "mai": Decimal("0"),
                    "mai_min": None,
                    "mai_max": None,
                    "precio": _decimal(row["precio_energia_indexado_usd_mwh"]),
                    "pmme": _decimal(row["pmme_usd_mwh"]),
                    "bands": Counter(),
                },
            )
            cmg = _decimal(row["cmg_usd_mwh"])
            pci = _decimal(row["pci_usd_mwh"])
            mai = _decimal(row["mai_usd_mwh"])
            group["intervalos"] += 1
            group["cmg"] += cmg
            group["pci"] += pci
            group["mai"] += mai
            group["mai_min"] = mai if group["mai_min"] is None else min(group["mai_min"], mai)
            group["mai_max"] = mai if group["mai_max"] is None else max(group["mai_max"], mai)
            band = row.get("banda_ma", "")
            group["bands"][band] += 1
            band_counts[band] += 1
    result: list[dict[str, object]] = []
    for key in sorted(groups, key=lambda item: (item[1], int(item[2]), item[0])):
        group = groups[key]
        count = Decimal(group["intervalos"])
        bands: Counter[str] = group["bands"]
        dominant = sorted(bands.items(), key=lambda item: (-item[1], item[0]))[0][0]
        result.append(
            {
                "periodo": group["periodo"],
                "fecha_operacional": group["fecha_operacional"],
                "hora_operacional": group["hora_operacional"],
                "hora_mes_operacional": group["hora_mes_operacional"],
                "zona": group["zona"],
                "barra_oferta": group["barra_oferta"],
                "tension_oferta_kv": group["tension_oferta_kv"],
                "intervalos_15min": group["intervalos"],
                "cmg_promedio_usd_mwh": str(group["cmg"] / count),
                "precio_energia_indexado_usd_mwh": str(group["precio"]),
                "pci_promedio_usd_mwh": str(group["pci"] / count),
                "mai_promedio_usd_mwh": str(group["mai"] / count),
                "mai_min_usd_mwh": str(group["mai_min"]),
                "mai_max_usd_mwh": str(group["mai_max"]),
                "banda_predominante": dominant,
                "pmme_usd_mwh": str(group["pmme"]),
                "nota": (
                    "Promedio simple informativo de 4 intervalos; el cálculo productivo es 15min."
                ),
            }
        )
    return result, band_counts


def _aggregate_regulated_energy(paths: Sequence[Path]) -> list[dict[str, object]]:
    groups: dict[tuple[str, str, str], dict[str, Decimal | str | int]] = {}
    for path in paths:
        for row in _read_csv(path):
            key = (row["zona"], row["nombre_corto"], row["metodo_asignacion"])
            group = groups.setdefault(
                key,
                {
                    "zona": row["zona"],
                    "nombre_corto": row["nombre_corto"],
                    "metodo_asignacion": row["metodo_asignacion"],
                    "filas_15min": 0,
                    "original_kwh": Decimal("0"),
                    "asignada_kwh": Decimal("0"),
                },
            )
            group["filas_15min"] = int(group["filas_15min"]) + 1
            group["original_kwh"] = _decimal(group["original_kwh"]) + _decimal(
                row["energia_retiro_original_kwh"]
            )
            group["asignada_kwh"] = _decimal(group["asignada_kwh"]) + _decimal(
                row["energia_asignada_kwh"]
            )
    result: list[dict[str, object]] = []
    for key in sorted(groups):
        group = groups[key]
        original = abs(_decimal(group["original_kwh"])) / Decimal("1000")
        assigned = abs(_decimal(group["asignada_kwh"])) / Decimal("1000")
        participation = Decimal("0") if original == 0 else assigned / original * Decimal("100")
        result.append(
            {
                "zona": group["zona"],
                "nombre_corto": group["nombre_corto"],
                "metodo_asignacion": group["metodo_asignacion"],
                "filas_15min": group["filas_15min"],
                "energia_regulada_mwh": str(original),
                "energia_asignada_licitacion_mwh": str(assigned),
                "participacion_licitacion_pct": str(participation),
                "convencion": "Valores informados como magnitud positiva de demanda.",
            }
        )
    return result


def _equivalent_energy_rows(
    dvc_hour_rows: Sequence[dict[str, str]],
) -> list[dict[str, object]]:
    fields = (
        "periodo",
        "fecha_operacional",
        "hora_operacional",
        "hora_mes_operacional",
        "energia_equivalente_z2_mwh",
        "energia_equivalente_z3_mwh",
        "energia_equivalente_total_mwh",
    )
    return [{field: row.get(field, "") for field in fields} for row in dvc_hour_rows]


def _daily_summary(dvc_hour_rows: Sequence[dict[str, str]]) -> list[dict[str, object]]:
    groups: dict[str, dict[str, Decimal]] = defaultdict(
        lambda: {
            "energy_z2": Decimal("0"),
            "energy_z3": Decimal("0"),
            "dvc_z2": Decimal("0"),
            "dvc_z3": Decimal("0"),
        }
    )
    for row in dvc_hour_rows:
        group = groups[row["fecha_operacional"]]
        group["energy_z2"] += _decimal(row["energia_equivalente_z2_mwh"])
        group["energy_z3"] += _decimal(row["energia_equivalente_z3_mwh"])
        group["dvc_z2"] += _decimal(row["dvc_z2_usd"])
        group["dvc_z3"] += _decimal(row["dvc_z3_usd"])
    return [
        {
            "fecha": date,
            "energia_z2": str(values["energy_z2"]),
            "energia_z3": str(values["energy_z3"]),
            "energia_total": str(values["energy_z2"] + values["energy_z3"]),
            "dvc_z2": str(values["dvc_z2"]),
            "dvc_z3": str(values["dvc_z3"]),
            "dvc_total": str(values["dvc_z2"] + values["dvc_z3"]),
        }
        for date, values in sorted(groups.items())
    ]


def _cell(
    sheet: Any,
    value: object,
    *,
    style: str = "body",
    number_format: str | None = None,
) -> Any:
    cell: Any = WriteOnlyCell(sheet, value=cast(Any, value))
    if style == "title":
        cell.font = Font(name="Aptos Display", size=20, bold=True, color=_WHITE)
        cell.fill = PatternFill("solid", fgColor=_BLUE)
        cell.alignment = Alignment(vertical="center")
    elif style == "section":
        cell.font = Font(name="Aptos", size=12, bold=True, color=_WHITE)
        cell.fill = PatternFill("solid", fgColor=_TEAL)
        cell.alignment = Alignment(vertical="center")
    elif style == "header":
        cell.font = Font(name="Aptos", size=10, bold=True, color=_WHITE)
        cell.fill = PatternFill("solid", fgColor=_BLUE)
        cell.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True,
        )
        cell.border = Border(bottom=_THIN_GREY)
    elif style == "kpi_label":
        cell.font = Font(name="Aptos", size=9, bold=True, color=_DARK)
        cell.fill = PatternFill("solid", fgColor=_LIGHT_BLUE)
        cell.alignment = Alignment(wrap_text=True)
    elif style == "kpi_value":
        cell.font = Font(name="Aptos Display", size=16, bold=True, color=_BLUE)
        cell.fill = PatternFill("solid", fgColor="F7FAFC")
    elif style == "kpi_dvc":
        cell.font = Font(name="Aptos Display", size=16, bold=True, color="C00000")
        cell.fill = PatternFill("solid", fgColor=_RED)
    elif style == "note":
        cell.font = Font(name="Aptos", size=8, italic=True, color="5B6573")
        cell.fill = PatternFill("solid", fgColor="F7FAFC")
        cell.alignment = Alignment(vertical="top", wrap_text=True)
    elif style == "pass":
        cell.font = Font(name="Aptos", size=10, bold=True, color="375623")
        cell.fill = PatternFill("solid", fgColor=_GREEN)
    elif style == "warning":
        cell.font = Font(name="Aptos", size=10, bold=True, color="7F6000")
        cell.fill = PatternFill("solid", fgColor=_AMBER)
    elif style == "fail":
        cell.font = Font(name="Aptos", size=10, bold=True, color="9C0006")
        cell.fill = PatternFill("solid", fgColor=_RED)
    else:
        cell.font = Font(name="Aptos", size=10, color=_DARK)
        cell.alignment = Alignment(vertical="top", wrap_text=False)
    if number_format:
        cell.number_format = number_format
    return cell


def _styled_row(
    sheet: Any,
    values: Sequence[object],
    *,
    style: str = "body",
) -> list[Any]:
    return [_cell(sheet, value, style=style) for value in values]


def _set_widths(sheet: Any, widths: Mapping[int, float]) -> None:
    for column, width in widths.items():
        sheet.column_dimensions[get_column_letter(column)].width = width


def _write_table_sheet(
    workbook: Workbook,
    name: str,
    headers: Sequence[str],
    rows: Iterable[Mapping[str, object]],
    *,
    widths: Mapping[int, float] | None = None,
    rounded_parameters: bool = False,
) -> tuple[str, int]:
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
    sheet.append(_styled_row(sheet, headers, style="header"))
    for row_number, row in enumerate(materialized, start=2):
        is_rounding_note = rounded_parameters and row.get("parametro") == "nota_redondeo"
        if is_rounding_note:
            sheet.row_dimensions[row_number].height = 105
        sheet.append(
            [
                _cell(
                    sheet,
                    _number(row.get(header, "")),
                    style="note" if is_rounding_note else "body",
                    number_format=(
                        parameter_cell_format(row)
                        if rounded_parameters and header == "valor"
                        else None
                    ),
                )
                for header in headers
            ]
        )
    count = len(materialized)
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{count + 1}"
    return name, count


def _stream_csv_detail(
    workbook: Workbook,
    base_name: str,
    path: Path,
) -> tuple[list[str], int]:
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=_DELIMITER)
        if reader.fieldnames is None:
            raise DataContractError(f"CSV sin encabezado: {path}.")
        headers = list(reader.fieldnames)
        tracker = AutoWidthTracker()
        tracker.observe(headers)
        for row in reader:
            tracker.observe([row.get(header, "") for header in headers])

    minimums = {index: min(24, max(11, len(header) + 1)) for index, header in enumerate(headers, 1)}
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, delimiter=_DELIMITER)
        sheet_index = 1
        sheet = workbook.create_sheet(base_name)
        configure_sheet_view(sheet)
        tracker.apply(sheet, minimums=minimums, maximum=48)
        names = [base_name]
        sheet.freeze_panes = "A2"
        sheet.append(_styled_row(sheet, headers, style="header"))
        total = 0
        current = 0
        for row in reader:
            if current >= _MAX_DETAIL_ROWS:
                sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{current + 1}"
                sheet_index += 1
                name = f"{base_name}_{sheet_index}"
                names.append(name)
                sheet = workbook.create_sheet(name)
                configure_sheet_view(sheet)
                tracker.apply(sheet, minimums=minimums, maximum=48)
                sheet.freeze_panes = "A2"
                sheet.append(_styled_row(sheet, headers, style="header"))
                current = 0
            sheet.append([_cell(sheet, _number(row.get(header, ""))) for header in headers])
            total += 1
            current += 1
        sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{current + 1}"
        return names, total


def _parameter_rows(
    contract: dict[str, Any],
    tender: dict[str, Any],
    methodology: dict[str, Any],
    ma_summary: dict[str, Any],
    dvc_summary: dict[str, Any],
) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []

    def add(
        section: str,
        parameter: str,
        value: object,
        unit: str = "",
        source: str = "",
    ) -> None:
        rows.append(
            {
                "seccion": section,
                "parametro": parameter,
                "valor": value,
                "unidad": unit,
                "fuente": source,
            }
        )

    add("Contrato", "contract_id", contract.get("contract_id"), source="contract.toml")
    add(
        "Contrato",
        "adjudicatario",
        contract.get("supplier_name"),
        source="contract.toml",
    )
    add(
        "Contrato",
        "precio_base",
        contract.get("price_base_usd_mwh"),
        "US$/MWh",
        "contract.toml",
    )
    add(
        "Contrato",
        "inicio_suministro",
        contract.get("supply_start"),
        source="contract.toml",
    )
    add(
        "Contrato",
        "fin_suministro",
        contract.get("supply_end"),
        source="contract.toml",
    )
    indexation = (
        contract.get("indexation", {}) if isinstance(contract.get("indexation"), dict) else {}
    )
    for key, unit in (
        ("coefficient_a1", "p.u."),
        ("coefficient_a2", "p.u."),
        ("index_1_id", ""),
        ("index_2_id", ""),
        ("lag_months", "meses"),
        ("window_months", "meses"),
        ("base_window_start", ""),
        ("base_window_end", ""),
        ("require_complete_window", ""),
    ):
        add("Indexación contractual", key, indexation.get(key), unit, "contract.toml")
    award = tender.get("award", {}) if isinstance(tender.get("award"), dict) else {}
    add(
        "Adjudicación",
        "ofertas_adjudicadas",
        ", ".join(award.get("awarded_offer_ids", [])),
        source="tender.toml",
    )
    add(
        "Adjudicación",
        "adjudicatario",
        award.get("supplier_name"),
        source="tender.toml",
    )
    add(
        "Adjudicación",
        "precio_adjudicado",
        award.get("price_usd_mwh"),
        "US$/MWh",
        "tender.toml",
    )
    add("Licitación", "tipo_proceso", tender.get("process_type"), source="tender.toml")
    capabilities = (
        tender.get("capabilities", {}) if isinstance(tender.get("capabilities"), dict) else {}
    )
    for key, value in sorted(capabilities.items()):
        add("Capacidades", str(key), value, source="tender.toml")
    ma = contract.get("ma", {}) if isinstance(contract.get("ma"), dict) else {}
    add("MA", "PMMe", ma.get("pmme_usd_mwh"), "US$/MWh", "contract.toml")
    multipliers = ma.get("multipliers", {}) if isinstance(ma.get("multipliers"), dict) else {}
    for key, value in sorted(multipliers.items()):
        add("MA", f"multiplicador_{key}", value, "p.u.", "contract.toml")
    thresholds = ma_summary.get("contract_parameters", {}).get("thresholds_usd_mwh", {})
    if isinstance(thresholds, dict):
        for key, value in thresholds.items():
            add("MA", str(key), value, "US$/MWh", "mai_15min summary")
    policy = ParameterRoundingPolicy.model_validate(contract.get("rounding", {}))
    if has_parameter_rounding(ma_summary):
        add("Metodología", "política_redondeo", policy.policy_id, source="contract.toml")
        add("Metodología", "nota_redondeo", ROUNDING_NOTE, source="contract.toml")
    price = ma_summary.get("price_calculation", {})
    if isinstance(price, dict):
        for key in (
            "price_base_usd_mwh",
            "coefficient_a1",
            "coefficient_a2",
            "index_2_base",
            "index_2_current",
            "index_2_ratio",
            "price_energy_usd_mwh",
        ):
            add("Indexación CPI", key, price.get(key), source="mai_15min summary")
        for window_key, label in (
            ("index_2_base_window", "Ventana CPI base"),
            ("index_2_current_window", "Ventana CPI mensual"),
        ):
            window = price.get(window_key, {})
            if isinstance(window, dict):
                periods = window.get("periods", [])
                values = window.get("values", [])
                for period, value in zip(periods, values, strict=False):
                    add(label, str(period), value, "índice", "CPI CNE/BLS")
                add(
                    label,
                    "promedio",
                    price.get(
                        "index_2_base" if window_key == "index_2_base_window" else "index_2_current"
                    )
                    if has_parameter_rounding(ma_summary)
                    else window.get("average"),
                    "índice",
                    "CPI CNE/BLS",
                )
    metrics = dvc_summary.get("metrics", {}) if isinstance(dvc_summary.get("metrics"), dict) else {}
    add("DVC", "fmPO_Z2", metrics.get("fmPO_Z2"), source="modulación vigente")
    add("DVC", "fmPO_Z3", metrics.get("fmPO_Z3"), source="modulación vigente")
    dvc_contract = contract.get("dvc", {}) if isinstance(contract.get("dvc"), dict) else {}
    for key, unit in (
        ("kwh_per_mwh", "kWh/MWh"),
        ("withdrawal_sign_multiplier", "p.u."),
        ("reference_sum_tolerance", "p.u."),
        ("factor_tolerance", "p.u."),
        ("zero_energy_tolerance_mwh", "MWh"),
    ):
        add("DVC", key, dvc_contract.get(key), unit, "contract.toml")
    methodology_node = (
        methodology.get("methodology", {})
        if isinstance(methodology.get("methodology"), dict)
        else {}
    )
    add(
        "Metodología",
        "methodology_id",
        methodology_node.get("methodology_id"),
        source="calculation_methodology.json",
    )
    add(
        "Metodología",
        "granularidad_calculo",
        methodology_node.get("calculation_granularity"),
        source="calculation_methodology.json",
    )
    for point in contract.get("offer_points", []):
        if isinstance(point, dict):
            add(
                "Puntos de oferta",
                str(point.get("zone")),
                f"{point.get('official_bar_name')} {point.get('tension_kv')} kV",
                source="contract.toml",
            )
    for distributor in tender.get("distributors", []):
        if not isinstance(distributor, dict):
            continue
        distributor_id = str(distributor.get("distributor_id", ""))
        detail = (
            f"{distributor.get('name', '')}; zonas="
            f"{','.join(str(value) for value in distributor.get('zone_ids', []))}; "
            f"asignación={distributor.get('proration_method', '')}"
        )
        add("Distribuidoras", distributor_id, detail, source="tender.toml")
    for offer in tender.get("offers", []):
        if not isinstance(offer, dict):
            continue
        add(
            "Ofertas",
            str(offer.get("offer_id", "")),
            (
                f"bloques={','.join(str(value) for value in offer.get('block_ids', []))}; "
                f"regla={offer.get('grouping_rule', '')}; "
                f"independiente={offer.get('independent', '')}"
            ),
            source="tender.toml",
        )
    for source_record in tender.get("data_sources", []):
        if not isinstance(source_record, dict):
            continue
        add(
            "Fuentes de datos",
            str(source_record.get("source_id", "")),
            (
                f"{source_record.get('description', '')}; "
                f"schema={source_record.get('schema_id', '')}; "
                f"ruta_lógica={source_record.get('path', '')}"
            ),
            source="tender.toml",
        )
    for normative in contract.get("normative_sources", []):
        if not isinstance(normative, dict):
            continue
        add(
            "Fuentes normativas",
            str(normative.get("source_id", "")),
            (
                f"{normative.get('title', '')}; "
                f"referencia={normative.get('reference', '')}; "
                f"uso={normative.get('notes', '')}"
            ),
            source="contract.toml",
        )
    references = (
        dvc_summary.get("references", {}) if isinstance(dvc_summary.get("references"), dict) else {}
    )
    for reference_id, reference in sorted(references.items()):
        if not isinstance(reference, dict):
            continue
        add(
            "Referencias efectivas",
            str(reference_id),
            (
                f"dataset={reference.get('dataset_id', '')}; "
                f"archivo={Path(str(reference.get('path', ''))).name}; "
                f"sha256={reference.get('sha256', '')}"
            ),
            source="dvc_resumen",
        )
    return rows


def _methodology_rows(
    contract: dict[str, Any],
    methodology: dict[str, Any],
) -> list[tuple[str, str]]:
    dvc = methodology.get("dvc", {}) if isinstance(methodology.get("dvc"), dict) else {}
    ma = methodology.get("ma", {}) if isinstance(methodology.get("ma"), dict) else {}
    return [
        (
            "Objeto",
            "Cálculo mensual del Mecanismo de Ajuste de Precios y DVC del "
            f"contrato {contract.get('contract_id', '')}.",
        ),
        (
            "Precio indexado",
            "PrecioEnergía(m) = P0 * [a1 * Índice1(m)/Índice1(0) + a2 * CPI(m)/CPI(0)].",
        ),
        (
            "Ventana CPI",
            "Promedio completo de seis observaciones mensuales, "
            "con el rezago contractual configurado.",
        ),
        (
            "MA",
            str(
                ma.get(
                    "calculation_rule",
                    "Aplicación intervalar de las bandas MA al CMg 15min.",
                )
            ),
        ),
        (
            "DVC 15min",
            str(
                dvc.get(
                    "valuation_rule",
                    "DVC15 = MAi15 * energía equivalente15.",
                )
            ),
        ),
        (
            "Consolidación",
            str(
                dvc.get(
                    "hourly_consolidation_rule",
                    "Suma posterior por hora operacional.",
                )
            ),
        ),
        (
            "Clave temporal",
            "fecha_operacional + hora_operacional + cuarto_hora; el timestamp es auxiliar.",
        ),
        (
            "Convención de signo",
            "Retiros de demanda se reciben con signo de origen y la energía de DVC "
            "se informa como MWh equivalentes según la configuración contractual.",
        ),
        (
            "Puntos de oferta",
            "; ".join(
                f"{point.get('zone')}: {point.get('official_bar_name')} "
                f"{point.get('tension_kv')} kV"
                for point in contract.get("offer_points", [])
                if isinstance(point, dict)
            ),
        ),
        (
            "Trazabilidad",
            "Todos los datos del informe provienen de una publicación inmutable "
            "verificada; el Excel no recalcula el resultado económico.",
        ),
    ]


def _build_workbook(
    destination: Path,
    *,
    sources: OfficialReportSources,
    run: RunManifest,
    publication: PublicationRecord,
    ma_summary: dict[str, Any],
    dvc_summary: dict[str, Any],
    contract: dict[str, Any],
    tender: dict[str, Any],
    methodology: dict[str, Any],
    validation: ValidationReport,
    ma_hourly: Sequence[dict[str, object]],
    band_counts: Counter[str],
    regulated_energy: Sequence[dict[str, object]],
    dvc_hour_rows: Sequence[dict[str, str]],
    equivalent_energy: Sequence[dict[str, object]],
    daily: Sequence[dict[str, object]],
    ma_interval_rows: Mapping[str, Sequence[dict[str, str]]],
    expected_ma_intervals_by_zone: Mapping[str, int],
    cne_summary_rows: Sequence[dict[str, str]],
    cne_block_rows: Sequence[dict[str, object]],
    cne_distributor_rows: Sequence[dict[str, object]],
    code_normalization: Mapping[str, Any],
    normalization_rows: Sequence[Mapping[str, object]],
    package_id: str,
) -> tuple[tuple[str, ...], dict[str, int]]:
    workbook = Workbook(write_only=True)
    workbook.properties.title = f"Informe oficial MA/DVC {run.period}"
    workbook.properties.subject = f"Contrato {run.contract_id}"
    workbook.properties.creator = "Coordinador Eléctrico Nacional"
    workbook.properties.keywords = f"MA,DVC,{run.contract_id},auditoría"
    try:
        fixed_time = datetime.fromisoformat(publication.published_at_utc.replace("Z", "+00:00"))
        workbook.properties.created = fixed_time
        workbook.properties.modified = fixed_time
    except ValueError:
        pass

    sheet_names: list[str] = []
    row_counts: dict[str, int] = {}

    cover = workbook.create_sheet("Portada")
    configure_sheet_view(cover)
    sheet_names.append("Portada")
    _set_widths(cover, {1: 30, 2: 70, 3: 22, 4: 22})
    cover.append(
        [
            _cell(cover, "INFORME OFICIAL MA Y DVC", style="title"),
            _cell(cover, "", style="title"),
            _cell(cover, "", style="title"),
            _cell(cover, "", style="title"),
        ]
    )
    cover.append(
        [
            _cell(cover, f"Contrato {run.contract_id}", style="section"),
            _cell(cover, "", style="section"),
            _cell(cover, "", style="section"),
            _cell(cover, "", style="section"),
        ]
    )
    cover.append([])
    cover_rows = [
        ("Período", run.period),
        ("Contrato", run.contract_id),
        ("Adjudicatario", contract.get("supplier_name", "")),
        ("Run ID", run.run_id),
        ("Publication ID", publication.publication_id),
        ("Paquete", package_id),
        ("Versión de aplicación", run.application_version),
        ("Commit", run.git.commit),
        ("Estado de corrida", run.status.value),
        ("Estado de validación", validation.status.value),
        ("Publicable", "SÍ" if run.publishable else "NO"),
        ("Fecha de publicación UTC", publication.published_at_utc),
        (
            "Normalización de códigos",
            f"PASS · {code_normalization.get('normalized_rows', 0)} filas normalizadas · "
            f"{code_normalization.get('requires_review_rows', 0)} pendientes",
        ),
        ("SHA-256 manifest corrida", publication.run_manifest_sha256),
        ("SHA-256 outputs", publication.output_set_sha256),
        (
            "SHA-256 ZIP",
            "Se distribuye como sidecar externo .sha256 para evitar circularidad.",
        ),
    ]
    for label, value in cover_rows:
        style = "pass" if label in {"Estado de validación", "Publicable"} else "kpi_label"
        cover.append(
            [
                _cell(cover, label, style=style),
                _cell(cover, value, style="body"),
            ]
        )
    cover.append([])
    cover.append(
        [
            _cell(cover, "Nota de uso", style="section"),
            _cell(cover, "", style="section"),
        ]
    )
    cover.append(
        [
            _cell(
                cover,
                "Este libro es un reporte de resultados ya calculados. "
                "No sustituye los artefactos CSV canónicos ni recalcula MA/DVC.",
                style="body",
            )
        ]
    )
    cover.append([])
    cover.append(
        [
            _cell(cover, "Interpretación del DVC", style="section"),
            _cell(cover, "", style="section"),
        ]
    )
    cover.append([_cell(cover, DVC_INTERPRETATION_NOTE, style="note")])
    if has_parameter_rounding(ma_summary):
        cover.append([_cell(cover, ROUNDING_NOTE, style="note")])

    summary = workbook.create_sheet("Resumen")
    configure_sheet_view(summary)
    sheet_names.append("Resumen")
    _set_widths(summary, {1: 18, 2: 18, 3: 18, 4: 18, 5: 4, 6: 68, 7: 16})
    summary.append(
        [
            _cell(summary, "RESUMEN EJECUTIVO", style="title"),
            _cell(summary, "", style="title"),
            _cell(summary, "", style="title"),
            _cell(summary, "", style="title"),
        ]
    )
    metrics = dvc_summary.get("metrics", {}) if isinstance(dvc_summary.get("metrics"), dict) else {}
    price = (
        ma_summary.get("price_calculation", {})
        if isinstance(ma_summary.get("price_calculation"), dict)
        else {}
    )
    kpis = [
        ("Precio energía indexado", price.get("price_energy_usd_mwh"), "US$/MWh"),
        ("DVC total", metrics.get("DVC_total_usd"), "US$"),
        ("Energía equivalente total", metrics.get("energia_eq_total_mwh"), "MWh"),
        ("Horas operacionales", metrics.get("operational_hours_observed"), "h"),
        ("DVC Zona 2", metrics.get("DVC_zona2_usd"), "US$"),
        ("DVC Zona 3", metrics.get("DVC_zona3_usd"), "US$"),
        ("Energía equivalente Z2", metrics.get("energia_eq_z2_mwh"), "MWh"),
        ("Energía equivalente Z3", metrics.get("energia_eq_z3_mwh"), "MWh"),
    ]
    for start in range(0, len(kpis), 4):
        subset = kpis[start : start + 4]
        label_cells = [_cell(summary, label, style="kpi_label") for label, _, _ in subset]
        if start == 0:
            label_cells.extend(
                [
                    _cell(summary, ""),
                    _cell(summary, "Interpretación del DVC", style="section"),
                ]
            )
        summary.append(label_cells)
        value_cells: list[Any] = []
        for label, value, _unit in subset:
            if label == "Precio energía indexado":
                number_format = parameter_number_format(ma_summary)
            elif label.startswith("DVC"):
                number_format = DVC_NUMBER_FORMAT
            elif label.startswith("Energía"):
                number_format = ENERGY_NUMBER_FORMAT
            else:
                number_format = HOURS_NUMBER_FORMAT
            value_cells.append(
                _cell(
                    summary,
                    _number(value),
                    style="kpi_dvc" if label == "DVC total" else "kpi_value",
                    number_format=number_format,
                )
            )
        if start == 0:
            value_cells.extend(
                [
                    _cell(summary, ""),
                    _cell(summary, DVC_INTERPRETATION_NOTE, style="note"),
                ]
            )
        summary.append(value_cells)
        unit_cells = [_cell(summary, unit, style="body") for _, _, unit in subset]
        if start == 0:
            unit_cells.extend([_cell(summary, ""), _cell(summary, "")])
        summary.append(unit_cells)
    summary.append([])
    daily_header_row = ((len(kpis) + 3) // 4) * 3 + 3
    daily_headers = [
        "Fecha",
        "DVC Z2",
        "DVC Z3",
        "DVC total",
        "Energía Z2",
        "Energía Z3",
        "Energía total",
    ]
    summary.append(_styled_row(summary, daily_headers, style="header"))
    for row in daily:
        summary.append(
            [
                row["fecha"],
                float(_decimal(row["dvc_z2"])),
                float(_decimal(row["dvc_z3"])),
                float(_decimal(row["dvc_total"])),
                float(_decimal(row["energia_z2"])),
                float(_decimal(row["energia_z3"])),
                float(_decimal(row["energia_total"])),
            ]
        )
    band_header_row = daily_header_row + len(daily) + 2
    summary.append([])
    summary.append(_styled_row(summary, ["Banda MA", "Intervalos 15min"], style="header"))
    for band, count in sorted(band_counts.items()):
        summary.append([band, count])
    dvc_chart = LineChart()
    dvc_chart.title = "DVC diario por zona"
    dvc_chart.y_axis.title = "US$"
    dvc_chart.x_axis.title = "Fecha operacional"
    dvc_chart.height = 8
    dvc_chart.width = 16
    dvc_chart.add_data(
        Reference(
            summary,
            min_col=2,
            max_col=4,
            min_row=daily_header_row,
            max_row=daily_header_row + len(daily),
        ),
        titles_from_data=True,
    )
    dvc_chart.set_categories(
        Reference(
            summary,
            min_col=1,
            min_row=daily_header_row + 1,
            max_row=daily_header_row + len(daily),
        )
    )
    summary.add_chart(dvc_chart, "I2")
    energy_chart = BarChart()
    energy_chart.type = "col"
    energy_chart.style = 10
    energy_chart.grouping = "stacked"
    energy_chart.overlap = 100
    energy_chart.title = "Energía equivalente diaria"
    energy_chart.y_axis.title = "MWh"
    energy_chart.height = 8
    energy_chart.width = 16
    energy_chart.add_data(
        Reference(
            summary,
            min_col=5,
            max_col=6,
            min_row=daily_header_row,
            max_row=daily_header_row + len(daily),
        ),
        titles_from_data=True,
    )
    energy_chart.set_categories(
        Reference(
            summary,
            min_col=1,
            min_row=daily_header_row + 1,
            max_row=daily_header_row + len(daily),
        )
    )
    summary.add_chart(energy_chart, "I18")
    band_chart = BarChart()
    band_chart.title = "Distribución de bandas MA"
    band_chart.y_axis.title = "Intervalos 15min"
    band_chart.height = 7
    band_chart.width = 12
    band_chart.add_data(
        Reference(
            summary,
            min_col=2,
            min_row=band_header_row,
            max_row=band_header_row + len(band_counts),
        ),
        titles_from_data=True,
    )
    band_chart.set_categories(
        Reference(
            summary,
            min_col=1,
            min_row=band_header_row + 1,
            max_row=band_header_row + len(band_counts),
        )
    )
    summary.add_chart(band_chart, "I34")

    methodology_sheet = workbook.create_sheet("Metodologia")
    configure_sheet_view(methodology_sheet)
    sheet_names.append("Metodologia")
    _set_widths(methodology_sheet, {1: 26, 2: 110})
    methodology_sheet.append(
        [
            _cell(methodology_sheet, "METODOLOGÍA", style="title"),
            _cell(methodology_sheet, "", style="title"),
        ]
    )
    methodology_sheet.append(
        _styled_row(
            methodology_sheet,
            ["Elemento", "Definición"],
            style="header",
        )
    )
    for label, value in _methodology_rows(contract, methodology):
        methodology_sheet.append(
            [
                _cell(methodology_sheet, label, style="kpi_label"),
                _cell(methodology_sheet, value),
            ]
        )

    name, count = write_contract_summary_sheet(
        workbook,
        summary_rows=cne_summary_rows,
    )
    sheet_names.append(name)
    row_counts[name] = count

    for zone in ("Z2", "Z3"):
        name, count = write_ma_interval_sheet(
            workbook,
            zone=zone,
            rows=ma_interval_rows[zone],
            expected_intervals=expected_ma_intervals_by_zone[zone],
            parameter_number_format=parameter_number_format(ma_summary),
        )
        sheet_names.append(name)
        row_counts[name] = count

    parameters = _parameter_rows(contract, tender, methodology, ma_summary, dvc_summary)
    name, count = _write_table_sheet(
        workbook,
        "Parametros",
        ("seccion", "parametro", "valor", "unidad", "fuente"),
        parameters,
        widths={1: 22, 2: 35, 3: 48, 4: 14, 5: 32},
        rounded_parameters=has_parameter_rounding(ma_summary),
    )
    sheet_names.append(name)
    row_counts[name] = count

    name, count = _write_table_sheet(
        workbook,
        "Asignacion_Energia",
        (
            "zona",
            "nombre_corto",
            "metodo_asignacion",
            "filas_15min",
            "energia_regulada_mwh",
            "energia_asignada_licitacion_mwh",
            "participacion_licitacion_pct",
            "convencion",
        ),
        regulated_energy,
        widths={1: 10, 2: 24, 3: 20, 4: 14, 5: 24, 6: 30, 7: 24, 8: 45},
    )
    sheet_names.append(name)
    row_counts[name] = count

    for sheet_name, path in (
        ("Asignacion_DX", sources.allocation_factors),
        ("Factores_FR", sources.reference_factors),
        ("Factores_Perdidas", sources.losses),
        ("Modulacion", sources.modulation),
    ):
        rows = list(_read_csv(path))
        headers = list(rows[0]) if rows else []
        name, count = _write_table_sheet(workbook, sheet_name, headers, rows)
        sheet_names.append(name)
        row_counts[name] = count

    ma_headers = tuple(ma_hourly[0]) if ma_hourly else ()
    name, count = _write_table_sheet(workbook, "MA_Horario", ma_headers, ma_hourly)
    sheet_names.append(name)
    row_counts[name] = count

    dvc_headers = list(dvc_hour_rows[0]) if dvc_hour_rows else []
    name, count = _write_table_sheet(
        workbook,
        "DVC_Horario",
        dvc_headers,
        dvc_hour_rows,
    )
    sheet_names.append(name)
    row_counts[name] = count

    contract_counts = write_contract_trace_sheets(
        workbook,
        block_rows=cne_block_rows,
        distributor_rows=cne_distributor_rows,
    )
    for contract_name in (CONTRACT_BLOCK_SHEET, DISTRIBUTOR_SUMMARY_SHEET):
        sheet_names.append(contract_name)
        row_counts[contract_name] = contract_counts[contract_name]

    name, count = write_code_normalization_sheet(
        workbook,
        mappings=normalization_rows,
    )
    sheet_names.append(name)
    row_counts[name] = count

    detail_names, detail_count = _stream_csv_detail(
        workbook,
        "DVC_15min",
        sources.dvc_interval,
    )
    sheet_names.extend(detail_names)
    row_counts["DVC_15min"] = detail_count

    energy_headers = tuple(equivalent_energy[0]) if equivalent_energy else ()
    name, count = _write_table_sheet(
        workbook,
        "Energia_Equivalente",
        energy_headers,
        equivalent_energy,
    )
    sheet_names.append(name)
    row_counts[name] = count

    controls_rows = [
        {
            "check_id": check.check_id,
            "categoria": check.category.value,
            "estado": check.status.value,
            "titulo": check.title,
            "mensaje": check.message,
            "tolerancia": check.tolerance or "",
            "fuentes": ", ".join(check.source_files),
            "duracion_s": check.duration_seconds,
        }
        for check in validation.checks
    ]
    name, count = _write_table_sheet(
        workbook,
        "Controles",
        (
            "check_id",
            "categoria",
            "estado",
            "titulo",
            "mensaje",
            "tolerancia",
            "fuentes",
            "duracion_s",
        ),
        controls_rows,
        widths={1: 36, 2: 24, 3: 12, 4: 34, 5: 70, 6: 18, 7: 48, 8: 14},
    )
    sheet_names.append(name)
    row_counts[name] = count

    source_rows = [
        {
            "rol": record.role.value,
            "ruta_logica": record.logical_path,
            "tamano_bytes": record.size_bytes,
            "sha256": record.sha256,
            "snapshot": ("" if record.snapshot_mode is None else record.snapshot_mode.value),
        }
        for record in run.files
        if record.role.value in {"input", "configuration", "template"}
    ]
    name, count = _write_table_sheet(
        workbook,
        "Fuentes",
        ("rol", "ruta_logica", "tamano_bytes", "sha256", "snapshot"),
        source_rows,
        widths={1: 18, 2: 90, 3: 18, 4: 70, 5: 18},
    )
    sheet_names.append(name)
    row_counts[name] = count

    manifest_sheet = workbook.create_sheet("Manifiesto")
    configure_sheet_view(manifest_sheet)
    sheet_names.append("Manifiesto")
    _set_widths(manifest_sheet, {1: 30, 2: 95, 3: 70})
    manifest_sheet.append(
        [
            _cell(manifest_sheet, "TRAZABILIDAD Y MANIFIESTO", style="title"),
            _cell(manifest_sheet, "", style="title"),
            _cell(manifest_sheet, "", style="title"),
        ]
    )
    manifest_sheet.append(
        _styled_row(
            manifest_sheet,
            ["Campo", "Valor", "Nota"],
            style="header",
        )
    )
    manifest_rows = [
        ("package_id", package_id, "Identidad determinística del paquete."),
        ("run_id", run.run_id, "Corrida fuente sellada."),
        ("publication_id", publication.publication_id, "Publicación inmutable fuente."),
        (
            "run_manifest_sha256",
            publication.run_manifest_sha256,
            "Integridad de la corrida.",
        ),
        (
            "output_set_sha256",
            publication.output_set_sha256,
            "Conjunto de outputs y validaciones.",
        ),
        ("git_commit", run.git.commit, "Código exacto ejecutado."),
        (
            "package_manifest",
            "manifest/package_manifest.json",
            "Manifest externo completo.",
        ),
        (
            "checksums",
            "manifest/CHECKSUMS.sha256",
            "SHA-256 de todos los miembros del paquete.",
        ),
        (
            "archive_sha256",
            "archivo sidecar .sha256",
            "Se mantiene fuera del ZIP para evitar circularidad.",
        ),
    ]
    for field, value, note in manifest_rows:
        manifest_sheet.append(
            [
                _cell(manifest_sheet, field, style="kpi_label"),
                _cell(manifest_sheet, value),
                _cell(manifest_sheet, note),
            ]
        )
    manifest_sheet.append([])
    manifest_sheet.append(
        _styled_row(
            manifest_sheet,
            ["Rol fuente", "Ruta lógica", "SHA-256"],
            style="header",
        )
    )
    for record in run.files:
        if record.role.value in {"input", "configuration", "template"}:
            manifest_sheet.append([record.role.value, record.logical_path, record.sha256])

    configure_workbook_views(workbook)
    destination.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(destination)
    canonicalize_zip_container(destination)
    return tuple(sheet_names), row_counts


def build_official_report(
    sources: OfficialReportSources,
    output_root: Path,
    *,
    package_id: str,
    report_name: str | None = None,
) -> OfficialReportResult:
    """Construye Excel y derivados sin recalcular MA/DVC."""

    run = RunManifest.model_validate_json(sources.run_manifest.read_bytes())
    publication = PublicationRecord.model_validate_json(sources.publication_manifest.read_bytes())
    validation = ValidationReport.model_validate_json(sources.validation_report.read_bytes())
    if run.run_id != publication.run_id or run.period != publication.period:
        raise DataContractError("Run y publicación no comparten identidad.")
    if validation.status.value == "FAIL":
        raise DataContractError("La validación formal fuente está en FAIL.")
    if not validation.decision.preseal_eligible:
        raise DataContractError("La validación formal fuente no era elegible antes del sellado.")
    if validation.run_id != run.run_id or validation.period != run.period:
        raise DataContractError("La validación formal fuente no comparte identidad con la corrida.")
    contract = tomllib.loads(sources.contract.read_text(encoding="utf-8"))
    tender = tomllib.loads(sources.tender.read_text(encoding="utf-8"))
    methodology = _load_json(sources.methodology)
    ma_summary = _load_json(sources.ma_summary)
    dvc_summary = _load_json(sources.dvc_summary)
    ma_hourly, band_counts = _aggregate_ma_hourly((sources.ma_z2, sources.ma_z3))
    regulated_energy = _aggregate_regulated_energy((sources.assigned_z2, sources.assigned_z3))
    dvc_hour_rows = list(_read_csv(sources.dvc_hour))
    equivalent_energy = _equivalent_energy_rows(dvc_hour_rows)
    daily = _daily_summary(dvc_hour_rows)
    ma_interval_rows = {
        "Z2": list(read_csv_rows(sources.ma_z2)),
        "Z3": list(read_csv_rows(sources.ma_z3)),
    }
    expected_ma_intervals_by_zone = {
        zone: expected_ma_intervals(ma_summary, dvc_summary, zone) for zone in ("Z2", "Z3")
    }
    cne_summary_rows = list(read_csv_rows(sources.dvc_contract_summary_csv))
    cne_summary_payload = _load_json(sources.dvc_contract_summary_json)
    json_rows = cne_summary_payload.get("rows")
    if not isinstance(json_rows, list) or json_rows != cne_summary_rows:
        raise DataContractError(
            "El resumen DVC CNE CSV no coincide exactamente con su proyección JSON."
        )
    cne_reconciliation = _load_json(sources.dvc_contract_reconciliation)
    code_normalization = _validated_code_normalization(
        _load_json(sources.contract_portions_manifest)
    )
    normalization_rows = [
        dict(row) for row in code_normalization.get("mappings", []) if isinstance(row, Mapping)
    ]
    dvc_metrics = (
        dvc_summary.get("metrics", {}) if isinstance(dvc_summary.get("metrics"), dict) else {}
    )
    validate_cne_totals(cne_summary_rows, dvc_metrics, cne_reconciliation)
    cne_block_rows = aggregate_cne_block_rows(sources.dvc_contract_interval)
    cne_distributor_rows = aggregate_distributor_rows(cne_block_rows)

    data_dir = output_root / "datos"
    report_dir = output_root / "reporte"
    metadata_dir = output_root / "metadata"
    ma_fields = tuple(ma_hourly[0]) if ma_hourly else ()
    energy_fields = tuple(regulated_energy[0]) if regulated_energy else ()
    equivalent_fields = tuple(equivalent_energy[0]) if equivalent_energy else ()
    ma_hourly_csv = data_dir / f"ma_horario__{run.period}.csv"
    regulated_csv = data_dir / f"energia_regulada__{run.period}.csv"
    equivalent_csv = data_dir / f"energia_equivalente_horaria__{run.period}.csv"
    cne_distributor_csv = data_dir / f"dvc_cne_distribuidora__{run.period}.csv"
    distributor_fields = tuple(cne_distributor_rows[0]) if cne_distributor_rows else ()
    row_counts = {
        "ma_horario_csv": _write_csv(ma_hourly_csv, ma_fields, ma_hourly),
        "energia_regulada_csv": _write_csv(regulated_csv, energy_fields, regulated_energy),
        "energia_equivalente_csv": _write_csv(equivalent_csv, equivalent_fields, equivalent_energy),
        "dvc_cne_distribuidora_csv": _write_csv(
            cne_distributor_csv, distributor_fields, cne_distributor_rows
        ),
    }
    parameter_rows = _parameter_rows(contract, tender, methodology, ma_summary, dvc_summary)
    parameters_json = metadata_dir / f"parametros_calculo__{run.period}.json"
    write_json_atomic(
        parameters_json,
        {
            "schema_version": "1.0.0",
            "period": run.period,
            "run_id": run.run_id,
            "source": "published_immutable_run",
            "parameters": _sanitize_external(parameter_rows),
            "ma_summary": {
                "methodology_id": ma_summary.get("methodology_id"),
                "calculation_engine": ma_summary.get("calculation_engine"),
                "source_granularity": ma_summary.get("source_granularity"),
                "output_granularity": ma_summary.get("output_granularity"),
                "price_calculation": _sanitize_external(ma_summary.get("price_calculation")),
                "contract_parameters": _sanitize_external(ma_summary.get("contract_parameters")),
                "operational_calendar": _sanitize_external(ma_summary.get("operational_calendar")),
            },
            "dvc_summary": {
                "methodology": _sanitize_external(dvc_summary.get("methodology")),
                "metrics": _sanitize_external(dvc_summary.get("metrics")),
                "references": _sanitize_external(dvc_summary.get("references")),
            },
        },
    )
    controls_json = metadata_dir / f"controles__{run.period}.json"
    write_json_atomic(
        controls_json,
        {
            "schema_version": "1.0.0",
            "period": run.period,
            "run_id": run.run_id,
            "status": validation.status.value,
            "summary": validation.summary.model_dump(mode="json"),
            "decision_scope": "formal_preseal",
            "decision": validation.decision.model_dump(mode="json"),
            "publication_gate": {
                "status": publication.status,
                "run_publishable": run.publishable,
                "accepted": True,
            },
            "checks": [
                {
                    "check_id": check.check_id,
                    "category": check.category.value,
                    "status": check.status.value,
                    "title": check.title,
                    "message": _sanitize_external(check.message),
                    "observed": _sanitize_external(check.observed),
                    "expected": _sanitize_external(check.expected),
                    "tolerance": check.tolerance,
                    "source_files": list(check.source_files),
                    "duration_seconds": check.duration_seconds,
                }
                for check in validation.checks
            ],
        },
    )
    code_normalization_json = metadata_dir / f"normalizacion_codigos__{run.period}.json"
    write_json_atomic(
        code_normalization_json,
        {
            "schema_version": "1.0.0",
            "period": run.period,
            "run_id": run.run_id,
            "source": sources.contract_portions_manifest.name,
            "normalization": _sanitize_external(code_normalization),
        },
    )

    workbook = report_dir / (
        report_name or f"Informe_Oficial_MA_DVC__{run.contract_id}__{run.period}.xlsx"
    )
    sheet_names, workbook_counts = _build_workbook(
        workbook,
        sources=sources,
        run=run,
        publication=publication,
        ma_summary=ma_summary,
        dvc_summary=dvc_summary,
        contract=contract,
        tender=tender,
        methodology=methodology,
        validation=validation,
        ma_hourly=ma_hourly,
        band_counts=band_counts,
        regulated_energy=regulated_energy,
        dvc_hour_rows=dvc_hour_rows,
        equivalent_energy=equivalent_energy,
        daily=daily,
        ma_interval_rows=ma_interval_rows,
        expected_ma_intervals_by_zone=expected_ma_intervals_by_zone,
        cne_summary_rows=cne_summary_rows,
        cne_block_rows=cne_block_rows,
        cne_distributor_rows=cne_distributor_rows,
        code_normalization=code_normalization,
        normalization_rows=normalization_rows,
        package_id=package_id,
    )
    row_counts.update(workbook_counts)
    presentation = require_official_workbook(
        workbook,
        expected_ma_intervals=expected_ma_intervals_by_zone,
        parameter_number_format=parameter_number_format(ma_summary),
    )
    presentation_validation_json = metadata_dir / f"presentacion_excel__{run.period}.json"
    presentation.write_json(presentation_validation_json)
    metrics = dvc_summary.get("metrics", {})
    economic_summary = {
        "price_energy_indexed_usd_mwh": ma_summary.get("price_calculation", {}).get(
            "price_energy_usd_mwh"
        ),
        "equivalent_energy_z2_mwh": metrics.get("energia_eq_z2_mwh"),
        "equivalent_energy_z3_mwh": metrics.get("energia_eq_z3_mwh"),
        "equivalent_energy_total_mwh": metrics.get("energia_eq_total_mwh"),
        "dvc_z2_usd": metrics.get("DVC_zona2_usd"),
        "dvc_z3_usd": metrics.get("DVC_zona3_usd"),
        "dvc_total_usd": metrics.get("DVC_total_usd"),
        "operational_hours": metrics.get("operational_hours_observed"),
    }
    methodology_node = (
        methodology.get("methodology", {})
        if isinstance(methodology.get("methodology"), dict)
        else {}
    )
    ma_methodology = methodology.get("ma", {}) if isinstance(methodology.get("ma"), dict) else {}
    dvc_methodology = methodology.get("dvc", {}) if isinstance(methodology.get("dvc"), dict) else {}
    contract_dvc = contract.get("dvc", {}) if isinstance(contract.get("dvc"), dict) else {}
    currency = str(contract.get("currency", "USD"))
    return OfficialReportResult(
        workbook=workbook,
        ma_hourly_csv=ma_hourly_csv,
        regulated_energy_csv=regulated_csv,
        equivalent_energy_csv=equivalent_csv,
        cne_distributor_csv=cne_distributor_csv,
        parameters_json=parameters_json,
        controls_json=controls_json,
        code_normalization_json=code_normalization_json,
        presentation_validation_json=presentation_validation_json,
        workbook_sheet_names=sheet_names,
        row_counts=row_counts,
        economic_summary=economic_summary,
        methodology_summary={
            "methodology_id": ma_summary.get("methodology_id")
            or methodology_node.get("methodology_id"),
            "calculation_engine": ma_summary.get("calculation_engine"),
            "source_granularity": methodology_node.get("source_granularity"),
            "calculation_granularity": methodology_node.get("calculation_granularity"),
            "report_granularity": methodology_node.get("report_granularity"),
            "ma_rule": ma_methodology.get("calculation_rule"),
            "dvc_rule": dvc_methodology.get("valuation_rule"),
            "hourly_consolidation_rule": dvc_methodology.get("hourly_consolidation_rule"),
            "report_is_calculation_engine": False,
        },
        units={
            "ma": f"{currency}/MWh",
            "energy": "MWh",
            "dvc": currency,
        },
        sign_convention={
            "withdrawal_source": "source_sign_preserved",
            "withdrawal_sign_multiplier": str(contract_dvc.get("withdrawal_sign_multiplier", "")),
            "regulated_energy_summary": "positive_demand_magnitude",
            "dvc": "DVC = MAi * equivalent_energy",
        },
    )


__all__ = [
    "OfficialReportResult",
    "OfficialReportSources",
    "build_official_report",
    "discover_official_report_sources",
]
