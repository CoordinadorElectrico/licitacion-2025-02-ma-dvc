"""Servicios canónicos para conservar identidad CNE hasta el DVC final.

La energía permanece separada por concesionaria, bloque, código CNE y
suministrador durante asignación, ruteo, modulación y valorización. Los
artefactos agregados v2 se derivan únicamente después del cálculo detallado.
"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from ..domain.artifacts import DVCIntervalV2, RetiroAsignadoIntervalV2
from ..domain.canonical_contract_codes import (
    CANONICAL_CONTRACT_CODES,
    CANONICAL_SUPPLIER,
    CANONICAL_SUPPLIER_ID,
    POLICY_ID,
    CanonicalCodeStatus,
    normalize_contract_code,
    refers_to_tender_2025_02,
)
from ..domain.contract import ZoneId
from ..domain.contractual_artifacts import (
    AssignedWithdrawalContractV1,
    ContractPortionV1,
    DVCContractIntervalV1,
    PurchasePointContractEnergyV1,
)
from ..domain.contractual_dimensions import (
    AssignmentMethod,
    ContractualDimensionCatalog,
)
from ..domain.errors import DataContractError
from ..domain.period import Period, parse_period
from ..domain.units import decimal_to_text
from ..infrastructure.artifact_io import iter_artifact_csv
from ..infrastructure.csv_io import csv_encoding, normalize_header, normalize_text
from .contract_allocation_service import normalize_contract_identifier
from .dvc_fast_path import CompiledModulation

TOLERANCE = Decimal("1e-9")
ENERGY_TOLERANCE = Decimal("1e-6")
DVC_TOLERANCE = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class ContractPortionBuildResult:
    """Porciones contractuales y evidencia de normalización de códigos."""

    portions: tuple[ContractPortionV1, ...]
    normalization: dict[str, Any]


class ContractCodeReviewRequired(DataContractError):
    """Bloquea el cálculo cuando una identidad contractual es ambigua."""

    def __init__(self, audit: dict[str, Any]) -> None:
        self.audit = audit
        rows = audit.get("requires_review_rows", 0)
        super().__init__(
            "La normalización de códigos contractuales requiere revisión: "
            f"filas={rows}; consulte el manifest de porciones contractuales."
        )


@dataclass(frozen=True, slots=True)
class _DvcAggregateSample:
    periodo: str
    fecha_operacional: date
    hora_operacional: int
    cuarto_hora: int
    hora_mes_operacional: int
    intervalo_operacional: str
    timestamp_referencia: str | None
    timestamp_referencia_ambigua: bool
    zona: ZoneId
    barra_punto_compra: str
    fm_punto_compra: Decimal
    fm_punto_oferta: Decimal
    factor_modulacion: Decimal
    mai_usd_mwh: Decimal
    metodologia_calculo: str


class DvcV2Accumulator:
    """Agrega DVC v2 después de valorizar cada identidad CNE."""

    def __init__(self) -> None:
        self._rows: dict[tuple[str, str, str], dict[str, Any]] = {}

    def add_values(
        self,
        *,
        periodo: str,
        fecha_operacional: date | str,
        hora_operacional: int,
        cuarto_hora: int,
        hora_mes_operacional: int,
        intervalo_operacional: str,
        timestamp_referencia: str | None,
        timestamp_referencia_ambigua: bool,
        zona: ZoneId | str,
        barra_punto_compra: str,
        energia_punto_compra_kwh: Decimal,
        fm_punto_compra: Decimal,
        fm_punto_oferta: Decimal,
        factor_modulacion: Decimal,
        energia_equivalente_mwh: Decimal,
        mai_usd_mwh: Decimal,
        dvc_usd: Decimal,
        source_rows_count: int,
        metodologia_calculo: str,
    ) -> None:
        zone_text = zona.value if isinstance(zona, ZoneId) else str(zona).upper()
        key = (
            zone_text,
            intervalo_operacional,
            normalize_text(barra_punto_compra),
        )
        item = self._rows.get(key)
        if item is None:
            self._rows[key] = {
                "sample": _DvcAggregateSample(
                    periodo=periodo,
                    fecha_operacional=(
                        fecha_operacional
                        if isinstance(fecha_operacional, date)
                        else date.fromisoformat(fecha_operacional)
                    ),
                    hora_operacional=hora_operacional,
                    cuarto_hora=cuarto_hora,
                    hora_mes_operacional=hora_mes_operacional,
                    intervalo_operacional=intervalo_operacional,
                    timestamp_referencia=timestamp_referencia,
                    timestamp_referencia_ambigua=timestamp_referencia_ambigua,
                    zona=zona if isinstance(zona, ZoneId) else ZoneId(zone_text),
                    barra_punto_compra=barra_punto_compra,
                    fm_punto_compra=fm_punto_compra,
                    fm_punto_oferta=fm_punto_oferta,
                    factor_modulacion=factor_modulacion,
                    mai_usd_mwh=mai_usd_mwh,
                    metodologia_calculo=metodologia_calculo,
                ),
                "energia_punto_compra_kwh": energia_punto_compra_kwh,
                "energia_equivalente_mwh": energia_equivalente_mwh,
                "dvc_usd": dvc_usd,
                "source_rows_count": source_rows_count,
            }
            return

        sample: _DvcAggregateSample = item["sample"]
        if (
            fm_punto_compra != sample.fm_punto_compra
            or fm_punto_oferta != sample.fm_punto_oferta
            or factor_modulacion != sample.factor_modulacion
            or mai_usd_mwh != sample.mai_usd_mwh
        ):
            raise DataContractError(
                f"Una llave DVC agregada recibió factores o MA incompatibles: {key}."
            )
        item["energia_punto_compra_kwh"] += energia_punto_compra_kwh
        item["energia_equivalente_mwh"] += energia_equivalente_mwh
        item["dvc_usd"] += dvc_usd
        item["source_rows_count"] += source_rows_count

    def add(self, row: DVCContractIntervalV1) -> None:
        self.add_values(
            periodo=row.periodo,
            fecha_operacional=row.fecha_operacional,
            hora_operacional=row.hora_operacional,
            cuarto_hora=row.cuarto_hora,
            hora_mes_operacional=row.hora_mes_operacional,
            intervalo_operacional=row.intervalo_operacional,
            timestamp_referencia=row.timestamp_referencia,
            timestamp_referencia_ambigua=row.timestamp_referencia_ambigua,
            zona=row.zona,
            barra_punto_compra=row.barra_punto_compra,
            energia_punto_compra_kwh=row.energia_punto_compra_kwh,
            fm_punto_compra=row.fm_punto_compra,
            fm_punto_oferta=row.fm_punto_oferta,
            factor_modulacion=row.factor_modulacion,
            energia_equivalente_mwh=row.energia_equivalente_mwh,
            mai_usd_mwh=row.mai_usd_mwh,
            dvc_usd=row.dvc_usd,
            source_rows_count=row.source_rows_count,
            metodologia_calculo=row.metodologia_calculo,
        )

    def totals_by_key(self) -> dict[tuple[str, str, str], tuple[Decimal, Decimal]]:
        """Totales exactos ya acumulados, reutilizables para conciliación."""

        return {
            key: (item["energia_equivalente_mwh"], item["dvc_usd"])
            for key, item in self._rows.items()
        }

    def merge(self, other: DvcV2Accumulator) -> None:
        """Fusiona un acumulador de otra zona/proceso sin perder precisión."""

        for key, incoming in other._rows.items():
            current = self._rows.get(key)
            if current is None:
                self._rows[key] = {
                    "sample": incoming["sample"],
                    "energia_punto_compra_kwh": incoming["energia_punto_compra_kwh"],
                    "energia_equivalente_mwh": incoming["energia_equivalente_mwh"],
                    "dvc_usd": incoming["dvc_usd"],
                    "source_rows_count": incoming["source_rows_count"],
                }
                continue
            sample: _DvcAggregateSample = current["sample"]
            incoming_sample: _DvcAggregateSample = incoming["sample"]
            if (
                incoming_sample.fm_punto_compra != sample.fm_punto_compra
                or incoming_sample.fm_punto_oferta != sample.fm_punto_oferta
                or incoming_sample.factor_modulacion != sample.factor_modulacion
                or incoming_sample.mai_usd_mwh != sample.mai_usd_mwh
            ):
                raise DataContractError(
                    f"Una llave DVC agregada recibió factores o MA incompatibles: {key}."
                )
            current["energia_punto_compra_kwh"] += incoming["energia_punto_compra_kwh"]
            current["energia_equivalente_mwh"] += incoming["energia_equivalente_mwh"]
            current["dvc_usd"] += incoming["dvc_usd"]
            current["source_rows_count"] += incoming["source_rows_count"]

    def rows(self) -> tuple[DVCIntervalV2, ...]:
        output: list[DVCIntervalV2] = []
        for key in sorted(self._rows):
            item = self._rows[key]
            sample: _DvcAggregateSample = item["sample"]
            output.append(
                DVCIntervalV2(
                    periodo=sample.periodo,
                    fecha_operacional=sample.fecha_operacional,
                    hora_operacional=sample.hora_operacional,
                    cuarto_hora=sample.cuarto_hora,
                    hora_mes_operacional=sample.hora_mes_operacional,
                    intervalo_operacional=sample.intervalo_operacional,
                    timestamp_referencia=sample.timestamp_referencia,
                    timestamp_referencia_ambigua=sample.timestamp_referencia_ambigua,
                    zona=sample.zona,
                    barra_punto_compra=sample.barra_punto_compra,
                    energia_punto_compra_kwh=item["energia_punto_compra_kwh"],
                    fm_punto_compra=sample.fm_punto_compra,
                    fm_punto_oferta=sample.fm_punto_oferta,
                    factor_modulacion=sample.factor_modulacion,
                    energia_equivalente_mwh=item["energia_equivalente_mwh"],
                    mai_usd_mwh=sample.mai_usd_mwh,
                    dvc_usd=item["dvc_usd"],
                    source_rows_count=item["source_rows_count"],
                    metodologia_calculo=sample.metodologia_calculo,
                )
            )
        return tuple(output)


class ContractSummaryAccumulator:
    """Acumula el resumen CNE sin materializar el detalle contractual."""

    def __init__(self) -> None:
        self._rows: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    @staticmethod
    def _empty_item() -> dict[str, Any]:
        return {
            "energy_z2": Decimal("0"),
            "energy_z3": Decimal("0"),
            "dvc_z2": Decimal("0"),
            "dvc_z3": Decimal("0"),
            "blocks": set(),
            "owners": set(),
        }

    def add_values(
        self,
        *,
        concesionaria_id: str,
        concesionaria_nombre: str,
        codigo_contrato_cne: str,
        suministrador_nombre_fuente: str,
        zona: ZoneId,
        bloque_id: str,
        nombre_corto: str,
        energia_equivalente_mwh: Decimal,
        dvc_usd: Decimal,
    ) -> None:
        key = (
            concesionaria_id,
            concesionaria_nombre,
            codigo_contrato_cne,
            suministrador_nombre_fuente,
        )
        item = self._rows.get(key)
        if item is None:
            item = self._empty_item()
            self._rows[key] = item
        suffix = zona.value.lower()
        item[f"energy_{suffix}"] += energia_equivalente_mwh
        item[f"dvc_{suffix}"] += dvc_usd
        item["blocks"].add(bloque_id)
        item["owners"].add(nombre_corto)

    def add(self, row: DVCContractIntervalV1) -> None:
        self.add_values(
            concesionaria_id=row.concesionaria_id,
            concesionaria_nombre=row.concesionaria_nombre,
            codigo_contrato_cne=row.codigo_contrato_cne,
            suministrador_nombre_fuente=row.suministrador_nombre_fuente,
            zona=row.zona,
            bloque_id=row.bloque_id.value,
            nombre_corto=row.nombre_corto,
            energia_equivalente_mwh=row.energia_equivalente_mwh,
            dvc_usd=row.dvc_usd,
        )

    def merge(self, other: ContractSummaryAccumulator) -> None:
        """Fusiona acumuladores de zonas/procesos independientes."""

        for key, incoming in other._rows.items():
            current = self._rows.get(key)
            if current is None:
                current = self._empty_item()
                self._rows[key] = current
            for field in ("energy_z2", "energy_z3", "dvc_z2", "dvc_z3"):
                current[field] += incoming[field]
            current["blocks"].update(incoming["blocks"])
            current["owners"].update(incoming["owners"])

    def rows(self) -> list[dict[str, Any]]:
        output: list[dict[str, Any]] = []
        for key, item in sorted(self._rows.items()):
            concession_id, concession_name, code, supplier = key
            energy_z2: Decimal = item["energy_z2"]
            energy_z3: Decimal = item["energy_z3"]
            dvc_z2: Decimal = item["dvc_z2"]
            dvc_z3: Decimal = item["dvc_z3"]
            output.append(
                {
                    "concesionaria_id": concession_id,
                    "concesionaria_nombre": concession_name,
                    "codigo_contrato_cne": code,
                    "suministrador": supplier,
                    "energia_equivalente_z2_mwh": decimal_to_text(energy_z2),
                    "energia_equivalente_z3_mwh": decimal_to_text(energy_z3),
                    "energia_equivalente_total_mwh": decimal_to_text(energy_z2 + energy_z3),
                    "dvc_z2_usd": decimal_to_text(dvc_z2),
                    "dvc_z3_usd": decimal_to_text(dvc_z3),
                    "dvc_total_usd": decimal_to_text(dvc_z2 + dvc_z3),
                    "bloques_incluidos": ",".join(sorted(item["blocks"])),
                    "nombres_cortos": ",".join(sorted(item["owners"])),
                }
            )
        return output


@dataclass(frozen=True, slots=True)
class ContractualReconciliation:
    """Resultado de conciliación entre detalle CNE y artefactos agregados."""

    status: str
    energy_delta_kwh: Decimal
    equivalent_energy_delta_mwh: Decimal
    dvc_delta_usd: Decimal
    compared_groups: int
    issues: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "energy_delta_kwh": decimal_to_text(self.energy_delta_kwh),
            "equivalent_energy_delta_mwh": decimal_to_text(self.equivalent_energy_delta_mwh),
            "dvc_delta_usd": decimal_to_text(self.dvc_delta_usd),
            "compared_groups": self.compared_groups,
            "issues": list(self.issues),
        }


def _decimal(value: Any, *, field: str) -> Decimal:
    text = str(value).strip().replace(",", ".")
    if text == "":
        return Decimal("0")
    try:
        return Decimal(text)
    except Exception as exc:  # pragma: no cover - defensive context
        raise DataContractError(f"{field} inválido: {value!r}.") from exc


def _read_dict_rows(
    path: Path,
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> list[dict[str, str]]:
    # Normaliza encabezados preservando los valores fuente.
    if not path.is_file():
        raise FileNotFoundError(f"No existe archivo: {path}")

    with path.open(
        "r",
        encoding=csv_encoding(encoding),
        errors="strict",
        newline="",
    ) as file:
        reader = csv.DictReader(file, delimiter=delimiter)
        if reader.fieldnames is None:
            raise DataContractError(f"CSV sin encabezado: {path}")

        normalized_fields = [normalize_header(name) for name in reader.fieldnames]
        if len(normalized_fields) != len(set(normalized_fields)):
            raise DataContractError(
                "Encabezados ambiguos después de normalización en "
                f"{path}: originales={reader.fieldnames}, "
                f"normalizados={normalized_fields}."
            )

        output: list[dict[str, str]] = []
        for row in reader:
            output.append(
                {
                    normalize_header(key): "" if value is None else str(value).strip()
                    for key, value in row.items()
                }
            )
        return output


def _read_factors(
    path: Path, *, delimiter: str = ";", encoding: str = "utf-8"
) -> dict[str, Decimal]:
    rows = _read_dict_rows(path, delimiter=delimiter, encoding=encoding)
    output: dict[str, Decimal] = {}
    for row in rows:
        owner = str(row.get("nombre_corto", "")).strip().upper()
        if not owner:
            continue
        output[owner] = _decimal(
            row.get("factor_licitacion_2025_02", "0"),
            field="factor_licitacion_2025_02",
        )
    return output


def _normalization_audit(
    *,
    period: str,
    records: Mapping[tuple[str, str, str, str, tuple[str, ...], str, str], dict[str, Any]],
) -> dict[str, Any]:
    mappings: list[dict[str, Any]] = []
    status_counts: Counter[str] = Counter()
    total_rows = 0
    total_energy = Decimal("0")
    canonical_codes: set[str] = set()
    for key, values in sorted(records.items()):
        source_code, source_supplier, canonical_code, status, reasons, zone, distributor = key
        row_count = int(values["row_count"])
        energy = Decimal(values["energy_kwh"])
        status_counts[status] += row_count
        total_rows += row_count
        total_energy += energy
        if canonical_code:
            canonical_codes.add(canonical_code)
        mappings.append(
            {
                "codigo_origen": source_code,
                "suministrador_origen": source_supplier,
                "codigo_normalizado": canonical_code,
                "suministrador_normalizado": (CANONICAL_SUPPLIER if canonical_code else ""),
                "zona": zone,
                "distribuidora": distributor,
                "estado": status,
                "motivos": list(reasons),
                "filas_fuente": row_count,
                "energia_fuente_kwh": decimal_to_text(energy),
                "grupos_balance": sorted(values["groups"]),
                "nombres_cortos": sorted(values["owners"]),
            }
        )
    review_rows = status_counts[CanonicalCodeStatus.REQUIRES_REVIEW.value]
    return {
        "schema_version": "1.0.0",
        "policy_id": POLICY_ID,
        "periodo": period,
        "status": "PASS" if review_rows == 0 else "FAIL",
        "whitelist_count": len(CANONICAL_CONTRACT_CODES),
        "whitelist": sorted(CANONICAL_CONTRACT_CODES),
        "source_rows": total_rows,
        "source_energy_kwh": decimal_to_text(total_energy),
        "unchanged_rows": status_counts[CanonicalCodeStatus.UNCHANGED.value],
        "normalized_rows": status_counts[CanonicalCodeStatus.NORMALIZED.value],
        "requires_review_rows": review_rows,
        "source_variants": len(mappings),
        "canonical_codes_observed": sorted(canonical_codes),
        "mappings": mappings,
    }


def build_contract_portions_with_audit(
    *,
    period: str | Period,
    catalog: ContractualDimensionCatalog,
    assignment_dx_path: Path,
    factors_path: Path,
    target_supplier_id: str = CANONICAL_SUPPLIER_ID,
    contract_code_prefix: str = "2025/02",
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> ContractPortionBuildResult:
    """Construye participaciones usando exclusivamente códigos canónicos permitidos."""

    parsed = parse_period(period)
    entries = catalog.entries_for_period(parsed)
    by_group = {entry.grupo_balance_esperado.upper(): entry for entry in entries}
    factors = _read_factors(factors_path, delimiter=delimiter, encoding=encoding)
    target_supplier = normalize_contract_identifier(target_supplier_id)
    if target_supplier != CANONICAL_SUPPLIER_ID:
        raise DataContractError(
            "La Licitación 2025/02 sólo admite ENEL_GENERACION como suministrador objetivo."
        )
    if contract_code_prefix != "2025/02":
        raise DataContractError("La política canónica sólo admite el prefijo contractual 2025/02.")

    total_by_group: defaultdict[str, Decimal] = defaultdict(Decimal)
    target_by_group_identity: defaultdict[tuple[str, str, str, str], Decimal] = defaultdict(Decimal)
    target_rows: defaultdict[tuple[str, str, str, str], int] = defaultdict(int)
    audit_records: dict[tuple[str, str, str, str, tuple[str, ...], str, str], dict[str, Any]] = {}

    rows = _read_dict_rows(assignment_dx_path, delimiter=delimiter, encoding=encoding)
    required = {"grupbalance", "suministrador", "codigo_cne", "energia_kwh"}
    if rows:
        missing = required - set(rows[0])
        if missing:
            raise DataContractError(
                f"Asignación DX sin columnas requeridas {sorted(missing)}: {assignment_dx_path}"
            )

    for row in rows:
        group_raw = str(row.get("grupbalance", "")).strip()
        if not group_raw:
            continue
        group = group_raw.upper()
        energy = _decimal(row.get("energia_kwh", "0"), field="energia_kwh")
        total_by_group[group] += energy

        entry = by_group.get(group)
        if entry is None:
            continue
        source_code = str(row.get("codigo_cne", "")).strip()
        if not refers_to_tender_2025_02(source_code):
            continue
        source_supplier = str(row.get("suministrador", "")).strip()
        resolution = normalize_contract_code(
            source_code=source_code,
            source_supplier=source_supplier,
            entry=entry,
        )
        audit_key = (
            resolution.source_code,
            resolution.source_supplier,
            resolution.canonical_code or "",
            resolution.status.value,
            resolution.reasons,
            resolution.zone or "",
            resolution.distributor or "",
        )
        audit_item = audit_records.setdefault(
            audit_key,
            {
                "row_count": 0,
                "energy_kwh": Decimal("0"),
                "groups": set(),
                "owners": set(),
            },
        )
        audit_item["row_count"] += 1
        audit_item["energy_kwh"] += energy
        audit_item["groups"].add(group_raw)
        audit_item["owners"].add(entry.nombre_corto)

        if not resolution.accepted:
            continue
        if resolution.canonical_code is None:
            raise AssertionError("Resolución aceptada sin código canónico.")
        supplier_id = resolution.canonical_supplier_id or CANONICAL_SUPPLIER_ID
        supplier_name = resolution.canonical_supplier or CANONICAL_SUPPLIER
        key = (group, resolution.canonical_code, supplier_id, supplier_name)
        target_by_group_identity[key] += energy
        target_rows[key] += 1

    audit = _normalization_audit(
        period=parsed.yyyymm,
        records=audit_records,
    )
    if audit["requires_review_rows"]:
        raise ContractCodeReviewRequired(audit)

    portions: list[ContractPortionV1] = []
    for entry in sorted(entries, key=lambda item: (item.zona.value, item.nombre_corto)):
        group = entry.grupo_balance_esperado.upper()
        identities = [
            (key, energy)
            for key, energy in target_by_group_identity.items()
            if key[0] == group and energy != 0
        ]
        if not identities:
            raise DataContractError(
                f"No hay identidad contractual canónica para {entry.nombre_corto} "
                f"en {parsed.yyyymm}."
            )
        target_total = sum((energy for _, energy in identities), Decimal("0"))
        if target_total == 0:
            raise DataContractError(f"Energía objetivo nula para {entry.nombre_corto}.")
        total_group = total_by_group[group]
        aggregate_factor = factors.get(entry.nombre_corto)
        if aggregate_factor is None:
            raise DataContractError(f"No existe factor agregado para {entry.nombre_corto}.")

        if entry.metodo_asignacion == AssignmentMethod.ASIGNACION_DX:
            if total_group == 0:
                raise DataContractError(f"Denominador DX nulo para {entry.nombre_corto}.")
            observed_factor = target_total / total_group
            if abs(observed_factor - aggregate_factor) > Decimal("1e-8"):
                raise DataContractError(
                    "Factor DX agregado no concilia con códigos normalizados para "
                    f"{entry.nombre_corto}: observado={observed_factor}, "
                    f"factor={aggregate_factor}."
                )
        elif abs(aggregate_factor - Decimal("1")) > TOLERANCE:
            raise DataContractError(
                f"Una asignación DIRECTO debe tener factor 1: {entry.nombre_corto}."
            )

        running_share = Decimal("0")
        sorted_identities = sorted(identities, key=lambda item: item[0][1:])
        for index, (key, energy) in enumerate(sorted_identities):
            group_source, code, supplier_id, supplier_name = key
            if code not in CANONICAL_CONTRACT_CODES:
                raise DataContractError(f"Código fuera de whitelist después de normalizar: {code}.")
            if index == len(sorted_identities) - 1:
                share = Decimal("1") - running_share
            else:
                share = energy / target_total
                running_share += share
            if share <= 0:
                raise DataContractError(
                    f"Participación no positiva para {entry.nombre_corto}/{code}."
                )
            portions.append(
                ContractPortionV1(
                    periodo=parsed.yyyymm,
                    nombre_corto=entry.nombre_corto,
                    concesionaria_id=entry.concesionaria_id,
                    concesionaria_nombre=entry.concesionaria_nombre,
                    distribuidora_id=entry.distribuidora_id,
                    grupo_balance_id=entry.grupo_balance_id,
                    grupo_balance_fuente=group_source,
                    zona=entry.zona,
                    bloque_id=entry.bloque_id,
                    metodo_asignacion=entry.metodo_asignacion,
                    codigo_contrato_cne=code,
                    suministrador_id=supplier_id,
                    suministrador_nombre_fuente=supplier_name,
                    energia_codigo_fuente_kwh=energy,
                    energia_licitacion_grupo_kwh=target_total,
                    energia_total_grupo_kwh=total_group,
                    participacion_dentro_licitacion=share,
                    factor_asignacion_agregado=aggregate_factor,
                    factor_sobre_retiro_original=share * aggregate_factor,
                    source_rows_count=target_rows[key],
                )
            )

    by_owner: defaultdict[str, Decimal] = defaultdict(Decimal)
    for portion in portions:
        by_owner[portion.nombre_corto] += portion.participacion_dentro_licitacion
    invalid = {owner: total for owner, total in by_owner.items() if abs(total - 1) > TOLERANCE}
    if invalid:
        raise DataContractError(
            f"Participaciones contractuales no suman 1 por propietario: {invalid}"
        )
    return ContractPortionBuildResult(tuple(portions), audit)


def build_contract_portions(
    *,
    period: str | Period,
    catalog: ContractualDimensionCatalog,
    assignment_dx_path: Path,
    factors_path: Path,
    target_supplier_id: str = CANONICAL_SUPPLIER_ID,
    contract_code_prefix: str = "2025/02",
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> tuple[ContractPortionV1, ...]:
    """Compatibilidad: devuelve porciones y exige normalización sin pendientes."""

    result = build_contract_portions_with_audit(
        period=period,
        catalog=catalog,
        assignment_dx_path=assignment_dx_path,
        factors_path=factors_path,
        target_supplier_id=target_supplier_id,
        contract_code_prefix=contract_code_prefix,
        delimiter=delimiter,
        encoding=encoding,
    )
    return result.portions


def portions_by_owner(
    portions: Iterable[ContractPortionV1],
) -> dict[str, tuple[ContractPortionV1, ...]]:
    grouped: defaultdict[str, list[ContractPortionV1]] = defaultdict(list)
    for portion in portions:
        grouped[portion.nombre_corto.upper()].append(portion)
    return {
        key: tuple(
            sorted(
                values,
                key=lambda item: (item.codigo_contrato_cne, item.suministrador_nombre_fuente),
            )
        )
        for key, values in grouped.items()
    }


def split_assigned_withdrawals(
    rows: Iterable[RetiroAsignadoIntervalV2],
    portions: Sequence[ContractPortionV1],
) -> tuple[AssignedWithdrawalContractV1, ...]:
    """Divide un retiro ya asignado sin alterar su total agregado."""

    by_owner = portions_by_owner(portions)
    output: list[AssignedWithdrawalContractV1] = []
    for row in rows:
        owner_portions = by_owner.get(row.nombre_corto.upper())
        if not owner_portions:
            raise DataContractError(f"Sin porciones CNE para {row.nombre_corto}.")
        running = Decimal("0")
        for index, portion in enumerate(owner_portions):
            if index == len(owner_portions) - 1:
                detail_energy = row.energia_asignada_kwh - running
            else:
                detail_energy = row.energia_asignada_kwh * portion.participacion_dentro_licitacion
                running += detail_energy
            output.append(
                AssignedWithdrawalContractV1(
                    periodo=row.periodo,
                    fecha_operacional=row.fecha_operacional,
                    hora_operacional=row.hora_operacional,
                    cuarto_hora=row.cuarto_hora,
                    hora_mes_operacional=row.hora_mes_operacional,
                    intervalo_operacional=row.intervalo_operacional,
                    timestamp_referencia=row.timestamp_referencia,
                    timestamp_referencia_ambigua=row.timestamp_referencia_ambigua,
                    zona=row.zona,
                    nombre_barra_retiro=row.nombre_barra_retiro,
                    tension_retiro_kv=row.tension_retiro_kv,
                    clave=row.clave,
                    nombre_corto=row.nombre_corto,
                    descripcion=row.descripcion,
                    metodo_asignacion=AssignmentMethod(row.metodo_asignacion),
                    factor_asignacion_agregado=row.factor_asignacion,
                    participacion_contractual=portion.participacion_dentro_licitacion,
                    factor_contractual_sobre_retiro=portion.factor_sobre_retiro_original,
                    energia_retiro_original_kwh=row.energia_retiro_original_kwh,
                    energia_asignada_agregada_kwh=row.energia_asignada_kwh,
                    energia_asignada_contractual_kwh=detail_energy,
                    concesionaria_id=portion.concesionaria_id,
                    concesionaria_nombre=portion.concesionaria_nombre,
                    distribuidora_id=portion.distribuidora_id,
                    grupo_balance_id=portion.grupo_balance_id,
                    grupo_balance_fuente=portion.grupo_balance_fuente,
                    bloque_id=portion.bloque_id,
                    codigo_contrato_cne=portion.codigo_contrato_cne,
                    suministrador_id=portion.suministrador_id,
                    suministrador_nombre_fuente=portion.suministrador_nombre_fuente,
                )
            )
    return tuple(output)


def value_contract_dvc_row(
    row: PurchasePointContractEnergyV1,
    *,
    mai_by_zone_interval: Mapping[tuple[str, str], Decimal],
    modulations_by_zone_bar: Mapping[tuple[str, str], CompiledModulation],
    methodology: str,
) -> DVCContractIntervalV1:
    """Valoriza una contribución contractual sin perder su identidad CNE."""

    zone = row.zona.value
    mai_key = (zone, row.intervalo_operacional)
    if mai_key not in mai_by_zone_interval:
        raise DataContractError(f"Sin MA para {mai_key}.")
    bar_key = (zone, normalize_text(row.barra_punto_compra))
    modulation = modulations_by_zone_bar.get(bar_key)
    if modulation is None:
        raise DataContractError(f"Sin modulación para {bar_key}.")
    energy_eq = row.energia_punto_compra_kwh * modulation.equivalent_energy_multiplier
    mai = mai_by_zone_interval[mai_key]
    dvc = energy_eq * mai
    return DVCContractIntervalV1(
        periodo=row.periodo,
        fecha_operacional=row.fecha_operacional,
        hora_operacional=row.hora_operacional,
        cuarto_hora=row.cuarto_hora,
        hora_mes_operacional=row.hora_mes_operacional,
        intervalo_operacional=row.intervalo_operacional,
        timestamp_referencia=row.timestamp_referencia,
        timestamp_referencia_ambigua=row.timestamp_referencia_ambigua,
        zona=row.zona,
        barra_punto_compra=modulation.display_name,
        nombre_corto=row.nombre_corto,
        concesionaria_id=row.concesionaria_id,
        concesionaria_nombre=row.concesionaria_nombre,
        distribuidora_id=row.distribuidora_id,
        grupo_balance_id=row.grupo_balance_id,
        grupo_balance_fuente=row.grupo_balance_fuente,
        bloque_id=row.bloque_id,
        metodo_asignacion=row.metodo_asignacion,
        codigo_contrato_cne=row.codigo_contrato_cne,
        suministrador_id=row.suministrador_id,
        suministrador_nombre_fuente=row.suministrador_nombre_fuente,
        energia_punto_compra_kwh=row.energia_punto_compra_kwh,
        fm_punto_compra=modulation.purchase_factor,
        fm_punto_oferta=modulation.offer_factor,
        factor_modulacion=modulation.modulation_factor,
        energia_equivalente_mwh=energy_eq,
        mai_usd_mwh=mai,
        dvc_usd=dvc,
        source_rows_count=row.source_rows_count,
        metodologia_calculo=methodology,
    )


def value_contract_dvc(
    rows: Iterable[PurchasePointContractEnergyV1],
    *,
    mai_by_zone_interval: Mapping[tuple[str, str], Decimal],
    modulations_by_zone_bar: Mapping[tuple[str, str], CompiledModulation],
    methodology: str,
) -> tuple[DVCContractIntervalV1, ...]:
    """Valoriza todas las contribuciones contractuales con el MA de su intervalo."""

    return tuple(
        value_contract_dvc_row(
            row,
            mai_by_zone_interval=mai_by_zone_interval,
            modulations_by_zone_bar=modulations_by_zone_bar,
            methodology=methodology,
        )
        for row in rows
    )


def reconcile_contract_dvc(
    detail_rows: Sequence[DVCContractIntervalV1],
    aggregate_rows: Sequence[DVCIntervalV2],
) -> ContractualReconciliation:
    """Concilia el detalle por la misma llave del artefacto DVC agregado v2."""

    detail: defaultdict[tuple[str, str, str], tuple[Decimal, Decimal, int]] = defaultdict(
        lambda: (Decimal("0"), Decimal("0"), 0)
    )
    for row in detail_rows:
        key = (row.zona.value, row.intervalo_operacional, normalize_text(row.barra_punto_compra))
        energy, dvc, count = detail[key]
        detail[key] = (energy + row.energia_equivalente_mwh, dvc + row.dvc_usd, count + 1)

    aggregate = {
        (row.zona.value, row.intervalo_operacional, normalize_text(row.barra_punto_compra)): row
        for row in aggregate_rows
    }
    issues: list[str] = []
    total_energy_delta = Decimal("0")
    total_dvc_delta = Decimal("0")
    all_keys = set(detail) | set(aggregate)
    for key in sorted(all_keys):
        detail_energy, detail_dvc, _ = detail.get(key, (Decimal("0"), Decimal("0"), 0))
        aggregate_row = aggregate.get(key)
        if aggregate_row is None:
            issues.append(f"DETAIL_ONLY:{key}")
            continue
        energy_delta = detail_energy - aggregate_row.energia_equivalente_mwh
        dvc_delta = detail_dvc - aggregate_row.dvc_usd
        total_energy_delta += energy_delta
        total_dvc_delta += dvc_delta
        if abs(energy_delta) > ENERGY_TOLERANCE or abs(dvc_delta) > DVC_TOLERANCE:
            issues.append(
                f"MISMATCH:{key}:energy={decimal_to_text(energy_delta)}:dvc={decimal_to_text(dvc_delta)}"
            )
    missing_detail = set(aggregate) - set(detail)
    for key in sorted(missing_detail):
        issues.append(f"AGGREGATE_ONLY:{key}")
    return ContractualReconciliation(
        status="PASS" if not issues else "FAIL",
        energy_delta_kwh=Decimal("0"),
        equivalent_energy_delta_mwh=total_energy_delta,
        dvc_delta_usd=total_dvc_delta,
        compared_groups=len(all_keys),
        issues=tuple(issues),
    )


def build_contract_summary(rows: Sequence[DVCContractIntervalV1]) -> list[dict[str, Any]]:
    """Consolida el resultado solicitado por la CNE."""

    grouped: defaultdict[tuple[str, str, str, str], dict[str, Any]] = defaultdict(
        lambda: {
            "energia_equivalente_z2_mwh": Decimal("0"),
            "energia_equivalente_z3_mwh": Decimal("0"),
            "dvc_z2_usd": Decimal("0"),
            "dvc_z3_usd": Decimal("0"),
            "bloques": set(),
            "nombres_cortos": set(),
        }
    )
    for row in rows:
        key = (
            row.concesionaria_id,
            row.concesionaria_nombre,
            row.codigo_contrato_cne,
            row.suministrador_nombre_fuente,
        )
        item = grouped[key]
        suffix = row.zona.value.lower()
        item[f"energia_equivalente_{suffix}_mwh"] += row.energia_equivalente_mwh
        item[f"dvc_{suffix}_usd"] += row.dvc_usd
        item["bloques"].add(row.bloque_id.value)
        item["nombres_cortos"].add(row.nombre_corto)

    output: list[dict[str, Any]] = []
    for key, item in sorted(grouped.items()):
        concession_id, concession_name, code, supplier = key
        energy_z2 = item["energia_equivalente_z2_mwh"]
        energy_z3 = item["energia_equivalente_z3_mwh"]
        dvc_z2 = item["dvc_z2_usd"]
        dvc_z3 = item["dvc_z3_usd"]
        output.append(
            {
                "concesionaria_id": concession_id,
                "concesionaria_nombre": concession_name,
                "codigo_contrato_cne": code,
                "suministrador": supplier,
                "energia_equivalente_z2_mwh": decimal_to_text(energy_z2),
                "energia_equivalente_z3_mwh": decimal_to_text(energy_z3),
                "energia_equivalente_total_mwh": decimal_to_text(energy_z2 + energy_z3),
                "dvc_z2_usd": decimal_to_text(dvc_z2),
                "dvc_z3_usd": decimal_to_text(dvc_z3),
                "dvc_total_usd": decimal_to_text(dvc_z2 + dvc_z3),
                "bloques_incluidos": ",".join(sorted(item["bloques"])),
                "nombres_cortos": ",".join(sorted(item["nombres_cortos"])),
            }
        )
    return output


def write_models(
    path: Path, model_type: type[Any], rows: Iterable[Any], *, delimiter: str = ";"
) -> int:
    """Escribe modelos contractuales de forma determinística."""

    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=model_type.csv_fields(), delimiter=delimiter)
        writer.writeheader()
        for row in rows:
            writer.writerow(row.to_csv_row())
            count += 1
    return count


def read_portions(path: Path, *, delimiter: str = ";") -> tuple[ContractPortionV1, ...]:
    return tuple(
        ContractPortionV1.model_validate(row)
        for row in _read_dict_rows(path, delimiter=delimiter, encoding="utf-8")
    )


def read_dvc_aggregate(path: Path, *, delimiter: str = ";") -> tuple[DVCIntervalV2, ...]:
    return tuple(iter_artifact_csv(path, DVCIntervalV2, delimiter=delimiter, encoding="utf-8"))


def write_summary_json(path: Path, payload: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


__all__ = [
    "ContractCodeReviewRequired",
    "ContractPortionBuildResult",
    "ContractSummaryAccumulator",
    "ContractualReconciliation",
    "DvcV2Accumulator",
    "build_contract_portions",
    "build_contract_portions_with_audit",
    "build_contract_summary",
    "portions_by_owner",
    "read_dvc_aggregate",
    "read_portions",
    "reconcile_contract_dvc",
    "split_assigned_withdrawals",
    "value_contract_dvc",
    "value_contract_dvc_row",
    "write_models",
    "write_summary_json",
]
