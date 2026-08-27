"""Servicios de catálogo contractual y perfil estructural de Asignación DX."""

from __future__ import annotations

import csv
import json
import re
import unicodedata
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal, cast

from ..domain.contract import ContractConfig
from ..domain.contractual_dimensions import (
    AssignmentMethod,
    ContractualDimensionCatalog,
    ContractualDimensionEntry,
)
from ..domain.errors import DataContractError
from ..domain.period import Period, parse_period
from ..domain.tender import ProrationMethod, TenderSpecification
from ..infrastructure.contractual_dimensions import load_contractual_dimension_catalog
from ..infrastructure.csv_io import (
    csv_encoding,
    read_csv_dicts,
    require_columns,
)
from ..infrastructure.hashing import sha256_file

ProfileStatus = Literal["PASS", "FAIL"]
_REQUIRED_DX_COLUMNS = ("grupbalance", "suministrador", "codigo_cne", "energia_kwh")


def normalize_contract_identifier(value: Any) -> str:
    """Normaliza identificadores sin alterar los valores fuente registrados."""

    text = unicodedata.normalize("NFKD", str(value).strip())
    text = "".join(character for character in text if not unicodedata.combining(character))
    text = text.upper()
    text = re.sub(r"[^A-Z0-9]+", "_", text)
    return re.sub(r"_+", "_", text).strip("_")


@dataclass(frozen=True, slots=True)
class CatalogValidationSummary:
    """Métricas de coherencia entre catálogo, licitación y maestro legado."""

    entries: int
    direct_entries: int
    dx_entries: int
    concessions: int
    balance_groups: int
    blocks: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _legacy_owner_map(path: Path, *, delimiter: str = ";") -> dict[str, dict[str, str]]:
    rows = read_csv_dicts(path, delimiter=delimiter, encoding="utf-8", normalize_keys=True)
    output: dict[str, dict[str, str]] = {}
    for row in rows:
        owner = str(row.get("nombre_corto", "")).strip().upper()
        if not owner:
            continue
        if owner in output:
            raise DataContractError(f"Propietario duplicado en maestro legado: {owner}.")
        output[owner] = row
    return output


def validate_contractual_catalog(
    catalog: ContractualDimensionCatalog,
    *,
    tender: TenderSpecification,
    contract: ContractConfig,
    legacy_owners_path: Path,
) -> CatalogValidationSummary:
    """Valida cobertura y consistencia sin modificar la valorización existente."""

    if catalog.contract_id != contract.contract_id or tender.tender_id != contract.contract_id:
        raise DataContractError(
            "El catálogo no corresponde al contrato y licitación seleccionados."
        )

    distributor_by_id = {item.distributor_id: item for item in tender.distributors}
    block_ids = {item.block_id for item in tender.blocks}
    legacy = _legacy_owner_map(legacy_owners_path)
    current = {
        entry.nombre_corto: entry for entry in catalog.entries_for_period(contract.supply_start)
    }

    if set(current) != set(legacy):
        raise DataContractError(
            "Cobertura contractual distinta al maestro legado: "
            f"faltantes={sorted(set(legacy) - set(current))}, "
            f"adicionales={sorted(set(current) - set(legacy))}."
        )

    expected_method = {
        AssignmentMethod.DIRECTO: ProrationMethod.DIRECT,
        AssignmentMethod.ASIGNACION_DX: ProrationMethod.MCYF,
    }
    for owner, entry in current.items():
        legacy_row = legacy[owner]
        if str(legacy_row.get("zona_licitacion", "")).strip().upper() != entry.zona.value:
            raise DataContractError(f"Zona inconsistente para {owner}.")
        if (
            str(legacy_row.get("metodo_asignacion", "")).strip().upper()
            != entry.metodo_asignacion.value
        ):
            raise DataContractError(f"Método inconsistente para {owner}.")
        distributor = distributor_by_id.get(entry.distribuidora_id)
        if distributor is None:
            raise DataContractError(
                f"Distribuidora desconocida para {owner}: {entry.distribuidora_id}."
            )
        if entry.zona.value not in distributor.zone_ids:
            raise DataContractError(f"Distribuidora y zona incompatibles para {owner}.")
        if distributor.proration_method != expected_method[entry.metodo_asignacion]:
            raise DataContractError(f"Método licitación-catálogo incompatible para {owner}.")
        if entry.bloque_id.value not in block_ids:
            raise DataContractError(f"Bloque desconocido para {owner}: {entry.bloque_id.value}.")
        if entry.metodo_asignacion == AssignmentMethod.DIRECTO and (
            entry.suministrador_directo_id != contract.supplier_id
            or entry.suministrador_directo_nombre != contract.supplier_name
        ):
            raise DataContractError(f"Suministrador directo inconsistente para {owner}.")

    return CatalogValidationSummary(
        entries=len(current),
        direct_entries=sum(
            entry.metodo_asignacion == AssignmentMethod.DIRECTO for entry in current.values()
        ),
        dx_entries=sum(
            entry.metodo_asignacion == AssignmentMethod.ASIGNACION_DX for entry in current.values()
        ),
        concessions=len({entry.concesionaria_id for entry in current.values()}),
        balance_groups=len({entry.grupo_balance_id for entry in current.values()}),
        blocks=tuple(sorted({entry.bloque_id.value for entry in current.values()})),
    )


@dataclass(frozen=True, slots=True)
class SourceCombination:
    """Combinación exacta observada para una dimensión DX."""

    period: str
    nombre_corto: str
    concesionaria_id: str
    distribuidora_id: str
    grupo_balance_id: str
    grupo_balance_fuente: str
    zona: str
    bloque_id: str
    metodo_asignacion: str
    codigo_contrato_cne: str
    suministrador_id: str
    suministrador_nombre_fuente: str
    source_rows_count: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ContractualProfileResult:
    """Perfil determinista y libre de montos económicos de Asignación DX."""

    payload: dict[str, Any]
    combinations: tuple[SourceCombination, ...]

    @property
    def status(self) -> ProfileStatus:
        return cast(ProfileStatus, self.payload["status"])


def _relative(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.name


def _read_period_profile(
    *,
    repo_root: Path,
    period: Period,
    path: Path,
    expected_dx: Mapping[str, ContractualDimensionEntry],
    known_direct_groups: Mapping[str, ContractualDimensionEntry],
    target_supplier_id: str,
    contract_code_prefix: str,
    delimiter: str,
    encoding: str,
) -> tuple[dict[str, Any], tuple[SourceCombination, ...], tuple[str, ...]]:
    if not path.is_file():
        raise FileNotFoundError(f"No existe Asignación DX para {period.yyyymm}: {path}")

    rows_total = 0
    rows_without_group = 0
    target_rows = 0
    target_without_group = 0
    direct_target_rows = 0
    unexpected_supplier_rows = 0
    unexpected_direct_supplier_rows = 0
    observed_target_groups: set[str] = set()
    observed_direct_groups: set[str] = set()
    unmatched_target_groups: set[str] = set()
    supplier_aliases: defaultdict[str, set[str]] = defaultdict(set)
    group_aliases: defaultdict[str, set[str]] = defaultdict(set)
    code_values: set[str] = set()
    combination_counts: defaultdict[tuple[str, str, str, str], int] = defaultdict(int)

    with path.open(
        "r",
        encoding=csv_encoding(encoding),
        errors="strict",
        newline="",
    ) as file:
        reader = csv.DictReader(file, delimiter=delimiter)
        if reader.fieldnames is None:
            raise DataContractError(f"No se pudo leer encabezado de Asignación DX: {path}")
        columns = require_columns(reader.fieldnames, _REQUIRED_DX_COLUMNS, source=path)

        for row in reader:
            rows_total += 1
            group_raw = str(row.get(columns["grupbalance"], "") or "").strip()
            supplier_raw = str(row.get(columns["suministrador"], "") or "").strip()
            code_raw = str(row.get(columns["codigo_cne"], "") or "").strip()
            group_key = group_raw.upper()
            supplier_id = normalize_contract_identifier(supplier_raw)

            if not group_raw:
                rows_without_group += 1
            else:
                group_aliases[group_key].add(group_raw)

            if not code_raw.startswith(contract_code_prefix):
                continue

            if not group_raw:
                target_rows += 1
                target_without_group += 1
                if supplier_id != target_supplier_id:
                    unexpected_supplier_rows += 1
                continue

            direct_entry = known_direct_groups.get(group_key)
            if direct_entry is not None:
                target_rows += 1
                allowed_direct_suppliers = {
                    normalize_contract_identifier(direct_entry.suministrador_directo_id or ""),
                    normalize_contract_identifier(direct_entry.suministrador_directo_nombre or ""),
                }
                allowed_direct_suppliers.discard("")
                if supplier_id not in allowed_direct_suppliers:
                    unexpected_direct_supplier_rows += 1
                    continue

                direct_target_rows += 1
                observed_direct_groups.add(group_key)
                canonical_supplier_id = direct_entry.suministrador_directo_id or supplier_id
                supplier_aliases[canonical_supplier_id].add(supplier_raw)
                code_values.add(code_raw)
                combination_counts[(group_key, group_raw, code_raw, supplier_raw)] += 1
                continue

            if supplier_id != target_supplier_id:
                unexpected_supplier_rows += 1
                continue

            target_rows += 1
            entry = expected_dx.get(group_key)
            if entry is None:
                unmatched_target_groups.add(group_raw)
                continue

            supplier_aliases[supplier_id].add(supplier_raw)
            code_values.add(code_raw)
            observed_target_groups.add(group_key)
            combination_counts[(group_key, group_raw, code_raw, supplier_raw)] += 1

    combinations: list[SourceCombination] = []
    for (group_key, group_raw, code_raw, supplier_raw), count in sorted(combination_counts.items()):
        entry = expected_dx.get(group_key) or known_direct_groups.get(group_key)
        if entry is None:
            raise DataContractError(f"Grupo contractual no resuelto durante perfil: {group_key}.")
        combination_supplier_id = (
            (entry.suministrador_directo_id or target_supplier_id)
            if entry.metodo_asignacion == AssignmentMethod.DIRECTO
            else target_supplier_id
        )
        combinations.append(
            SourceCombination(
                period=period.yyyymm,
                nombre_corto=entry.nombre_corto,
                concesionaria_id=entry.concesionaria_id,
                distribuidora_id=entry.distribuidora_id,
                grupo_balance_id=entry.grupo_balance_id,
                grupo_balance_fuente=group_raw,
                zona=entry.zona.value,
                bloque_id=entry.bloque_id.value,
                metodo_asignacion=entry.metodo_asignacion.value,
                codigo_contrato_cne=code_raw,
                suministrador_id=combination_supplier_id,
                suministrador_nombre_fuente=supplier_raw,
                source_rows_count=count,
            )
        )

    missing = sorted(set(expected_dx) - observed_target_groups)
    issues: list[str] = []
    if target_without_group:
        issues.append(f"{period.yyyymm}:TARGET_ROWS_WITHOUT_GROUP={target_without_group}")
    if unmatched_target_groups:
        issues.append(f"{period.yyyymm}:UNMATCHED_TARGET_GROUPS={sorted(unmatched_target_groups)}")
    if unexpected_supplier_rows:
        issues.append(
            f"{period.yyyymm}:CONTRACT_CODE_WITH_UNEXPECTED_SUPPLIER={unexpected_supplier_rows}"
        )
    if unexpected_direct_supplier_rows:
        issues.append(
            f"{period.yyyymm}:DIRECT_CONTRACT_WITH_UNEXPECTED_SUPPLIER="
            f"{unexpected_direct_supplier_rows}"
        )

    payload = {
        "source_path": _relative(path, repo_root),
        "source_sha256": sha256_file(path),
        "rows_total": rows_total,
        "rows_without_group": rows_without_group,
        "target_rows": target_rows,
        "target_rows_without_group": target_without_group,
        "direct_target_rows": direct_target_rows,
        "direct_target_groups_observed": sorted(observed_direct_groups),
        "direct_contract_with_unexpected_supplier_rows": unexpected_direct_supplier_rows,
        "contract_code_with_unexpected_supplier_rows": unexpected_supplier_rows,
        "target_groups_observed": sorted(observed_target_groups),
        "target_groups_missing": missing,
        "unmatched_target_groups": sorted(unmatched_target_groups),
        "contract_codes_exact": sorted(code_values),
        "supplier_aliases": {
            key: sorted(values) for key, values in sorted(supplier_aliases.items())
        },
        "group_aliases": {key: sorted(values) for key, values in sorted(group_aliases.items())},
        "contract_combinations": len(combinations),
    }
    return payload, tuple(combinations), tuple(issues)


def build_contractual_profile(
    *,
    repo_root: Path,
    catalog: ContractualDimensionCatalog,
    periods: Sequence[str | Period],
    assignment_paths: Mapping[str, Path],
    target_supplier_id: str,
    contract_code_prefix: str,
    catalog_path: Path,
    legacy_owners_path: Path,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> ContractualProfileResult:
    """Perfila seis archivos DX preservando códigos y nombres fuente exactos."""

    parsed_periods = tuple(parse_period(value) for value in periods)
    if len({item.yyyymm for item in parsed_periods}) != len(parsed_periods):
        raise DataContractError("La selección contiene períodos duplicados.")

    target_supplier = normalize_contract_identifier(target_supplier_id)
    all_combinations: list[SourceCombination] = []
    all_issues: list[str] = []
    period_payloads: dict[str, Any] = {}
    expected_union: set[str] = set()
    observed_union: set[str] = set()

    for period in parsed_periods:
        current = catalog.entries_for_period(period)
        expected_dx = {
            entry.grupo_balance_esperado.upper(): entry
            for entry in current
            if entry.metodo_asignacion == AssignmentMethod.ASIGNACION_DX
        }
        known_direct_groups = {
            entry.grupo_balance_esperado.upper(): entry
            for entry in current
            if entry.metodo_asignacion == AssignmentMethod.DIRECTO
        }
        expected_union.update(expected_dx)
        path = assignment_paths.get(period.yyyymm)
        if path is None:
            raise DataContractError(f"No se resolvió ruta de Asignación DX para {period.yyyymm}.")
        period_payload, combinations, issues = _read_period_profile(
            repo_root=repo_root,
            period=period,
            path=path,
            expected_dx=expected_dx,
            known_direct_groups=known_direct_groups,
            target_supplier_id=target_supplier,
            contract_code_prefix=contract_code_prefix,
            delimiter=delimiter,
            encoding=encoding,
        )
        observed_union.update(period_payload["target_groups_observed"])
        period_payloads[period.yyyymm] = period_payload
        all_combinations.extend(combinations)
        all_issues.extend(issues)

    never_observed = sorted(expected_union - observed_union)
    if never_observed:
        all_issues.append(f"NEVER_OBSERVED_TARGET_GROUPS={never_observed}")

    contract_codes = sorted({item.codigo_contrato_cne for item in all_combinations})
    supplier_aliases: defaultdict[str, set[str]] = defaultdict(set)
    group_codes: defaultdict[str, set[str]] = defaultdict(set)
    for item in all_combinations:
        supplier_aliases[item.suministrador_id].add(item.suministrador_nombre_fuente)
        group_codes[item.nombre_corto].add(item.codigo_contrato_cne)

    active_entries = catalog.entries_for_period(parsed_periods[0])
    direct_entries = [
        entry for entry in active_entries if entry.metodo_asignacion == AssignmentMethod.DIRECTO
    ]
    dx_entries = [
        entry
        for entry in active_entries
        if entry.metodo_asignacion == AssignmentMethod.ASIGNACION_DX
    ]
    payload: dict[str, Any] = {
        "schema_version": "1.0.0",
        "profile_id": "contractual_dimensions_2026s1_v1",
        "contract_id": catalog.contract_id,
        "status": "PASS" if not all_issues else "FAIL",
        "selection": {
            "periods": [item.yyyymm for item in parsed_periods],
            "target_supplier_id": target_supplier,
            "contract_code_prefix": contract_code_prefix,
            "catalog_path": _relative(catalog_path, repo_root),
            "catalog_sha256": sha256_file(catalog_path),
            "legacy_owners_path": _relative(legacy_owners_path, repo_root),
            "legacy_owners_sha256": sha256_file(legacy_owners_path),
        },
        "catalog": {
            "entries": len(active_entries),
            "direct_entries": len(direct_entries),
            "dx_entries": len(dx_entries),
            "concessions": sorted({entry.concesionaria_id for entry in active_entries}),
            "balance_groups": sorted({entry.grupo_balance_id for entry in active_entries}),
            "blocks": sorted({entry.bloque_id.value for entry in active_entries}),
            "direct_contract_identities": sorted(
                {
                    (
                        entry.codigo_contrato_directo,
                        entry.suministrador_directo_id,
                        entry.suministrador_directo_nombre,
                    )
                    for entry in direct_entries
                }
            ),
        },
        "periods": period_payloads,
        "cross_period": {
            "target_groups_expected": sorted(expected_union),
            "target_groups_observed": sorted(observed_union),
            "target_groups_never_observed": never_observed,
            "contract_codes_exact": contract_codes,
            "supplier_aliases": {
                key: sorted(values) for key, values in sorted(supplier_aliases.items())
            },
            "groups_with_multiple_contract_codes": {
                key: sorted(values)
                for key, values in sorted(group_codes.items())
                if len(values) > 1
            },
            "contract_combinations": len(all_combinations),
        },
        "blocking_issues": sorted(all_issues),
        "limitations": [
            "El perfil no versiona energía ni filas fuente; conserva estructura, códigos, aliases, conteos y hashes.",
            "La propagación de estas dimensiones hacia energía y DVC se implementa en la Fase 3.",
        ],
    }
    return ContractualProfileResult(
        payload=payload,
        combinations=tuple(
            sorted(all_combinations, key=lambda item: tuple(item.to_dict().values()))
        ),
    )


def write_profile_evidence(
    result: ContractualProfileResult,
    *,
    destination: Path,
) -> tuple[Path, Path, Path]:
    """Escribe JSON y CSV auditables sin copiar los archivos mensuales."""

    destination.mkdir(parents=True, exist_ok=True)
    profile_path = destination / "profile.json"
    combinations_path = destination / "contract_combinations.csv"
    coverage_path = destination / "coverage.csv"

    profile_path.write_text(
        json.dumps(result.payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    combination_fields = tuple(SourceCombination.__dataclass_fields__)
    with combinations_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=combination_fields, delimiter=";")
        writer.writeheader()
        writer.writerows(item.to_dict() for item in result.combinations)

    coverage_rows: list[dict[str, Any]] = []
    for period, payload in result.payload["periods"].items():
        observed = set(payload["target_groups_observed"])
        for group in result.payload["cross_period"]["target_groups_expected"]:
            coverage_rows.append(
                {
                    "periodo": period,
                    "grupo_balance_esperado": group,
                    "observado": "SI" if group in observed else "NO",
                }
            )
    with coverage_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=("periodo", "grupo_balance_esperado", "observado"),
            delimiter=";",
        )
        writer.writeheader()
        writer.writerows(coverage_rows)
    return profile_path, combinations_path, coverage_path


__all__ = [
    "CatalogValidationSummary",
    "ContractualProfileResult",
    "SourceCombination",
    "build_contractual_profile",
    "load_contractual_dimension_catalog",
    "normalize_contract_identifier",
    "validate_contractual_catalog",
    "write_profile_evidence",
]
