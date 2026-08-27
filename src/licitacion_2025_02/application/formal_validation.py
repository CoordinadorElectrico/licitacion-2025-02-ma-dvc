"""Framework formal de integridad y conciliación de corridas MA/DVC."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import perf_counter
from typing import Any

from ..domain.artifacts import (
    DVCHourV2,
    DVCIntervalV2,
    EnergiaPuntoCompraIntervalV2,
    MAIntervalV2,
    RetiroAsignadoIntervalV2,
)
from ..domain.contract import ZoneId
from ..domain.ma import calculate_ma
from ..domain.period import Period, parse_period
from ..domain.pricing import calculate_indexed_energy_price
from ..domain.validation import (
    ValidationCategory,
    ValidationCheck,
    ValidationDecision,
    ValidationPolicy,
    ValidationReport,
    ValidationStatus,
    derive_validation_status,
    summarize_checks,
)
from ..infrastructure.csv_io import csv_encoding, normalize_header
from ..infrastructure.hashing import sha256_file, sha256_text
from ..infrastructure.validation_report_io import write_validation_report
from .configuration_consistency import runtime_compatibility_check, tender_contract_checks
from .monthly_workflow import MonthlyPaths
from .project_configuration import ProjectConfiguration
from .run_context import utc_now_iso
from .validation_scanners import ArtifactScanResult, RowValidator, scan_artifact_csv


@dataclass(frozen=True, slots=True)
class ValidationRuntimeContext:
    """Evidencia disponible durante la validación formal."""

    performance_gate: Mapping[str, Any] | None = None
    clean_run: bool | None = None
    preseal_integrity: Mapping[str, Any] | None = None


def _portable(path: Path, root: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(root.resolve()).as_posix()
    except ValueError:
        return f"external/{sha256_text(resolved.as_posix())[:12]}-{resolved.name}"


def _check(
    check_id: str,
    category: ValidationCategory,
    status: ValidationStatus,
    title: str,
    message: str,
    *,
    observed: Mapping[str, Any] | None = None,
    expected: Mapping[str, Any] | None = None,
    tolerance: str | None = None,
    sources: tuple[Path, ...] = (),
    root: Path,
) -> ValidationCheck:
    return ValidationCheck(
        check_id=check_id,
        category=category,
        status=status,
        title=title,
        message=message,
        observed=dict(observed or {}),
        expected=dict(expected or {}),
        tolerance=tolerance,
        source_files=tuple(_portable(path, root) for path in sources),
    )


def _decimal(value: object, *, field: str) -> Decimal:
    try:
        number = Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"{field} no es Decimal: {value!r}.") from exc
    if not number.is_finite():
        raise ValueError(f"{field} no es finito: {value!r}.")
    return number


def _read_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"Se esperaba un objeto JSON en {path}.")
    return payload


def _required_int(payload: Mapping[str, object], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} debe ser un entero y se recibió {value!r}.")
    return value


def _runtime_check(
    check_id: str,
    category: ValidationCategory,
    title: str,
    payload: Mapping[str, Any] | None,
    *,
    root: Path,
) -> ValidationCheck:
    if payload is None:
        return _check(
            check_id,
            category,
            ValidationStatus.WARNING,
            title,
            "El control se completará durante el sellado de la corrida inmutable.",
            observed={"available": False},
            root=root,
        )
    raw_status = str(payload.get("status", "FAIL")).upper()
    status = ValidationStatus.PASS if raw_status == "PASS" else ValidationStatus.FAIL
    return _check(
        check_id,
        category,
        status,
        title,
        f"Control de {title.lower()}: {raw_status}.",
        observed=dict(payload),
        expected={"status": "PASS"},
        root=root,
    )


def _validate_inputs(
    project: ProjectConfiguration,
    paths: MonthlyPaths,
    period: Period,
) -> list[ValidationCheck]:
    checks: list[ValidationCheck] = []
    required = (
        *paths.external_inputs,
        project.contract_path,
        project.tender_path,
        project.validation_path,
    )
    missing = [path for path in required if not path.is_file()]
    empty = [path for path in required if path.is_file() and path.stat().st_size == 0]
    checks.append(
        _check(
            "inputs.required_files",
            ValidationCategory.INPUTS,
            ValidationStatus.PASS if not missing and not empty else ValidationStatus.FAIL,
            "Disponibilidad de insumos obligatorios",
            (
                f"{len(required)} insumos obligatorios disponibles y no vacíos."
                if not missing and not empty
                else f"Faltantes={len(missing)}; vacíos={len(empty)}."
            ),
            observed={
                "required": len(required),
                "missing": [_portable(path, project.repo_root) for path in missing],
                "empty": [_portable(path, project.repo_root) for path in empty],
            },
            expected={"missing": 0, "empty": 0},
            sources=tuple(path for path in required if path.is_file()),
            root=project.repo_root,
        )
    )

    wrong_period: list[str] = []
    for path in (paths.raw_cmg, paths.assignment_dx):
        filename = path.name.lower()
        if period.yyyymm not in filename and period.yymm not in filename:
            wrong_period.append(_portable(path, project.repo_root))
    checks.append(
        _check(
            "inputs.period_in_names",
            ValidationCategory.INPUTS,
            ValidationStatus.PASS if not wrong_period else ValidationStatus.FAIL,
            "Identidad mensual de insumos",
            (
                "Los archivos mensuales incorporan el período requerido."
                if not wrong_period
                else "Existen archivos mensuales cuyo nombre no identifica el período."
            ),
            observed={"invalid_paths": wrong_period},
            expected={"period": period.yyyymm, "yymm": period.yymm},
            root=project.repo_root,
        )
    )

    manifest_paths = (
        paths.ma_manifest,
        paths.withdrawals_manifest,
        paths.allocation_manifest,
        paths.contract_portions_manifest,
        paths.assigned_withdrawals_manifest,
        paths.assigned_withdrawals_contract_manifest,
        paths.reference_factors_manifest,
        paths.losses_manifest,
        paths.purchase_energy_manifest,
        paths.purchase_energy_contract_manifest,
        paths.dvc_manifest,
        paths.dvc_contract_manifest,
    )
    invalid_manifests: list[str] = []
    for path in manifest_paths:
        try:
            payload = _read_json(path)
            if not payload:
                invalid_manifests.append(_portable(path, project.repo_root))
        except (OSError, ValueError):
            invalid_manifests.append(_portable(path, project.repo_root))
    checks.append(
        _check(
            "inputs.stage_manifests",
            ValidationCategory.INPUTS,
            ValidationStatus.PASS if not invalid_manifests else ValidationStatus.FAIL,
            "Manifests de etapas productivas",
            (
                "Los manifests de las etapas existen y son JSON válidos."
                if not invalid_manifests
                else "Existen manifests faltantes o inválidos."
            ),
            observed={"invalid": invalid_manifests, "expected_count": len(manifest_paths)},
            expected={"invalid_count": 0},
            sources=tuple(path for path in manifest_paths if path.is_file()),
            root=project.repo_root,
        )
    )
    return checks


def _validate_contract(
    project: ProjectConfiguration,
    period: Period,
) -> list[ValidationCheck]:
    tender = project.tender
    contract = project.contract
    in_supply = contract.supply_start <= period.first_day <= contract.supply_end
    same_period = (
        tender.supply_start == contract.supply_start and tender.supply_end == contract.supply_end
    )
    award_consistent = tender.award is not None and (
        tender.award.supplier_name == contract.supplier_name
        and tender.award.price_usd_mwh == contract.price_base_usd_mwh
    )
    contract_zones = {point.zone.value for point in contract.offer_points}
    tender_zones = set(tender.zone_ids)
    zones_consistent = contract_zones == tender_zones
    capabilities = tender.capabilities
    ma_dvc_consistent = capabilities.ma_enabled and capabilities.dvc_enabled

    consistency = [
        *tender_contract_checks(tender, contract),
        runtime_compatibility_check(tender, project.validation.runtime),
    ]

    return [
        *consistency,
        _check(
            "contract.period",
            ValidationCategory.CONTRACT,
            ValidationStatus.PASS if in_supply and same_period else ValidationStatus.FAIL,
            "Vigencia contractual",
            "El período pertenece a la vigencia del contrato y de la licitación."
            if in_supply and same_period
            else "La vigencia contractual o de la licitación es inconsistente.",
            observed={
                "period": period.yyyymm,
                "contract_start": contract.supply_start.isoformat(),
                "contract_end": contract.supply_end.isoformat(),
                "tender_start": tender.supply_start.isoformat(),
                "tender_end": tender.supply_end.isoformat(),
            },
            root=project.repo_root,
        ),
        _check(
            "contract.award",
            ValidationCategory.CONTRACT,
            ValidationStatus.PASS if award_consistent else ValidationStatus.FAIL,
            "Adjudicación parametrizada",
            "Proveedor y precio base coinciden entre contrato y licitación."
            if award_consistent
            else "Contrato y licitación no contienen la misma adjudicación.",
            observed={
                "contract_supplier": contract.supplier_name,
                "contract_price": str(contract.price_base_usd_mwh),
                "tender_supplier": None if tender.award is None else tender.award.supplier_name,
                "tender_price": None if tender.award is None else str(tender.award.price_usd_mwh),
            },
            root=project.repo_root,
        ),
        _check(
            "contract.zones_and_offer_points",
            ValidationCategory.CONTRACT,
            ValidationStatus.PASS if zones_consistent else ValidationStatus.FAIL,
            "Zonas y puntos de oferta",
            "Las zonas del contrato coinciden con la entidad licitación."
            if zones_consistent
            else "Las zonas contractuales no coinciden con la licitación.",
            observed={
                "contract_zones": sorted(contract_zones),
                "tender_zones": sorted(tender_zones),
                "offer_points": [
                    {
                        "zone": point.zone.value,
                        "name": point.official_bar_name,
                        "tension_kv": point.tension_kv,
                    }
                    for point in contract.offer_points
                ],
            },
            root=project.repo_root,
        ),
        _check(
            "contract.exceptional_capabilities",
            ValidationCategory.CONTRACT,
            ValidationStatus.PASS if ma_dvc_consistent else ValidationStatus.FAIL,
            "Capacidades excepcionales MA/DVC",
            "MA y DVC están activados por la especificación de la licitación."
            if ma_dvc_consistent
            else "La licitación no habilita simultáneamente MA y DVC.",
            observed=capabilities.model_dump(mode="json"),
            root=project.repo_root,
        ),
    ]


def _ma_row_validator(
    project: ProjectConfiguration,
    indexed_price: Decimal,
    tolerance: Decimal,
) -> RowValidator:
    def validate(row: Mapping[str, str], _row_number: int) -> str | None:
        result = calculate_ma(
            row["cmg_usd_mwh"],
            indexed_price,
            project.contract.thresholds,
        )
        observed = {
            "precio": _decimal(row["precio_energia_indexado_usd_mwh"], field="precio"),
            "pci": _decimal(row["pci_usd_mwh"], field="pci"),
            "mai": _decimal(row["mai_usd_mwh"], field="mai"),
        }
        if abs(observed["precio"] - indexed_price) > tolerance:
            return "precio_energia_indexado_usd_mwh no coincide con el motor de precio"
        if abs(observed["pci"] - result.pci_usd_mwh) > tolerance:
            return "pci_usd_mwh no coincide con el motor MA"
        if abs(observed["mai"] - result.mai_usd_mwh) > tolerance:
            return "mai_usd_mwh no coincide con PCi - PrecioEnergía"
        if row["banda_ma"].strip() != result.band.value:
            return "banda_ma no coincide con la clasificación del motor"
        return None

    return validate


def _validate_price_ma(
    project: ProjectConfiguration,
    paths: MonthlyPaths,
    period: Period,
) -> tuple[list[ValidationCheck], dict[ZoneId, ArtifactScanResult]]:
    checks: list[ValidationCheck] = []
    scans: dict[ZoneId, ArtifactScanResult] = {}
    policy = project.validation
    expected_profile = project.expected_calendar_profile(period)
    expected_intervals = _required_int(expected_profile, "expected_15min_intervals_per_zone")

    price_result = calculate_indexed_energy_price(
        project.contract,
        project.cpi_observations(),
        period,
    )
    cpi_ok = (
        price_result.index_2_base_window.observation_count
        == project.contract.indexation.window_months
        and price_result.index_2_current_window.observation_count
        == project.contract.indexation.window_months
    )
    checks.append(
        _check(
            "price_ma.cpi_windows",
            ValidationCategory.PRICE_MA,
            ValidationStatus.PASS if cpi_ok else ValidationStatus.FAIL,
            "Ventanas CPI del precio indexado",
            "Las ventanas base y mensual contienen seis observaciones CPI."
            if cpi_ok
            else "La ventana CPI no contiene la cantidad contractual de observaciones.",
            observed={
                "base_count": price_result.index_2_base_window.observation_count,
                "current_count": price_result.index_2_current_window.observation_count,
                "base_periods": [item.iso for item in price_result.index_2_base_window.periods],
                "current_periods": [
                    item.iso for item in price_result.index_2_current_window.periods
                ],
            },
            expected={"window_months": project.contract.indexation.window_months},
            sources=(paths.cpi_dataset,),
            root=project.repo_root,
        )
    )
    thresholds = project.contract.thresholds
    checks.append(
        _check(
            "price_ma.indexed_price",
            ValidationCategory.PRICE_MA,
            ValidationStatus.PASS,
            "Precio de energía indexado",
            "El precio mensual fue recalculado desde la configuración y el CPI.",
            observed=price_result.as_dict(),
            expected={"positive": True},
            sources=(paths.cpi_dataset, project.contract_path),
            root=project.repo_root,
        )
    )
    checks.append(
        _check(
            "price_ma.thresholds",
            ValidationCategory.PRICE_MA,
            ValidationStatus.PASS,
            "Umbrales derivados del PMMe",
            "Los límites MA se derivaron una sola vez desde PMMe y multiplicadores.",
            observed={key: str(value) for key, value in thresholds.as_labelled_mapping().items()},
            expected={"pmme_usd_mwh": str(project.contract.ma.pmme_usd_mwh)},
            sources=(project.contract_path,),
            root=project.repo_root,
        )
    )

    edge_values = (
        thresholds.lower_cap_usd_mwh - Decimal("0.0001"),
        thresholds.lower_cap_usd_mwh,
        (thresholds.lower_cap_usd_mwh + thresholds.lower_trigger_usd_mwh) / 2,
        thresholds.lower_trigger_usd_mwh,
        (thresholds.lower_trigger_usd_mwh + thresholds.upper_trigger_usd_mwh) / 2,
        thresholds.upper_trigger_usd_mwh,
        (thresholds.upper_trigger_usd_mwh + thresholds.upper_cap_usd_mwh) / 2,
        thresholds.upper_cap_usd_mwh,
        thresholds.upper_cap_usd_mwh + Decimal("0.0001"),
    )
    edge_errors: list[str] = []
    for value in edge_values:
        result = calculate_ma(value, price_result.price_energy_usd_mwh, thresholds)
        if result.mai_usd_mwh != result.pci_usd_mwh - price_result.price_energy_usd_mwh:
            edge_errors.append(str(value))
    checks.append(
        _check(
            "price_ma.deterministic_edges",
            ValidationCategory.PRICE_MA,
            ValidationStatus.PASS if not edge_errors else ValidationStatus.FAIL,
            "Bordes determinísticos de bandas MA",
            "Los nueve casos de borde satisfacen MAi = PCi - PrecioEnergía."
            if not edge_errors
            else "Existe una inconsistencia en los bordes del mecanismo MA.",
            observed={"cases": len(edge_values), "invalid": edge_errors},
            expected={"cases": 9, "invalid": []},
            tolerance=str(policy.tolerances.price_usd_mwh_abs),
            sources=(project.contract_path,),
            root=project.repo_root,
        )
    )

    for zone in (ZoneId.Z2, ZoneId.Z3):
        scan = scan_artifact_csv(
            paths.ma_by_zone[zone],
            MAIntervalV2,
            policy,
            key_fields=("zona", "intervalo_operacional"),
            track_intervals=True,
            row_validator=_ma_row_validator(
                project,
                price_result.price_energy_usd_mwh,
                policy.tolerances.decimal_abs,
            ),
            validate_all_rows=True,
        )
        scans[zone] = scan
        point = project.offer_point(zone)
        coverage_ok = (
            scan.valid
            and scan.row_count == expected_intervals
            and scan.duplicate_keys == 0
            and scan.periods == {period.yyyymm}
            and scan.zones == {zone.value}
            and len(scan.interval_keys) == expected_intervals
        )
        checks.append(
            _check(
                f"price_ma.{zone.value.lower()}.artifact",
                ValidationCategory.PRICE_MA,
                ValidationStatus.PASS if coverage_ok else ValidationStatus.FAIL,
                f"MA intervalar {zone.value}",
                (
                    f"{scan.row_count:,} intervalos MA conciliados con el motor Python."
                    if coverage_ok
                    else "El artefacto MA presenta errores de schema, identidad o cobertura."
                ),
                observed={
                    "rows": scan.row_count,
                    "invalid_rows": scan.invalid_rows,
                    "duplicate_keys": scan.duplicate_keys,
                    "periods": sorted(scan.periods),
                    "zones": sorted(scan.zones),
                    "intervals": len(scan.interval_keys),
                    "examples": scan.examples,
                    "offer_point": point.official_bar_name,
                },
                expected={
                    "rows": expected_intervals,
                    "period": period.yyyymm,
                    "zone": zone.value,
                },
                tolerance=str(policy.tolerances.decimal_abs),
                sources=(paths.ma_by_zone[zone],),
                root=project.repo_root,
            )
        )
    return checks, scans


def _assigned_validator(policy: ValidationPolicy) -> RowValidator:
    def validate(row: Mapping[str, str], _row_number: int) -> str | None:
        factor = _decimal(row["factor_asignacion"], field="factor_asignacion")
        original = _decimal(row["energia_retiro_original_kwh"], field="energia_retiro_original_kwh")
        assigned = _decimal(row["energia_asignada_kwh"], field="energia_asignada_kwh")
        if factor < 0:
            return "factor_asignacion negativo"
        if abs(assigned - original * factor) > policy.tolerances.energy_kwh_abs:
            return "energia_asignada_kwh != energia_original * factor_asignacion"
        return None

    return validate


def _dvc_validator(project: ProjectConfiguration) -> RowValidator:
    policy = project.validation
    sign = project.contract.dvc.withdrawal_sign_multiplier
    kwh_per_mwh = project.contract.dvc.kwh_per_mwh

    def validate(row: Mapping[str, str], _row_number: int) -> str | None:
        purchase = _decimal(row["energia_punto_compra_kwh"], field="energia_punto_compra_kwh")
        fm_k = _decimal(row["fm_punto_compra"], field="fm_punto_compra")
        fm_po = _decimal(row["fm_punto_oferta"], field="fm_punto_oferta")
        factor = _decimal(row["factor_modulacion"], field="factor_modulacion")
        equivalent = _decimal(row["energia_equivalente_mwh"], field="energia_equivalente_mwh")
        mai = _decimal(row["mai_usd_mwh"], field="mai_usd_mwh")
        dvc = _decimal(row["dvc_usd"], field="dvc_usd")
        if fm_k <= 0 or fm_po <= 0:
            return "factor de modulación no positivo"
        expected_factor = fm_k / fm_po
        if abs(factor - expected_factor) > policy.tolerances.decimal_abs:
            return "factor_modulacion != fm_k/fm_po"
        expected_energy = purchase * factor * sign / kwh_per_mwh
        if abs(equivalent - expected_energy) > policy.tolerances.energy_mwh_abs:
            return "energía equivalente inconsistente"
        if abs(dvc - equivalent * mai) > policy.tolerances.dvc_usd_abs:
            return "DVC15 != Eeq * MAi"
        return None

    return validate


def _scan_simple_table(
    path: Path,
    *,
    required: tuple[str, ...],
    delimiter: str,
    encoding: str,
) -> tuple[list[dict[str, str]], tuple[str, ...]]:
    with path.open(
        "r",
        encoding=csv_encoding(encoding),
        errors="strict",
        newline="",
    ) as stream:
        reader = csv.DictReader(stream, delimiter=delimiter)
        fields = tuple(reader.fieldnames or ())
        normalized = {normalize_header(field) for field in fields}
        missing = tuple(field for field in required if normalize_header(field) not in normalized)
        return [dict(row) for row in reader], missing


def _validate_energy(
    project: ProjectConfiguration,
    paths: MonthlyPaths,
    period: Period,
) -> tuple[list[ValidationCheck], dict[ZoneId, ArtifactScanResult]]:
    checks: list[ValidationCheck] = []
    policy = project.validation
    assigned_scans: dict[ZoneId, ArtifactScanResult] = {}

    allocation_errors: list[str] = []
    try:
        rows, missing = _scan_simple_table(
            paths.allocation_factors,
            required=("nombre_corto", "zona_licitacion", "factor_licitacion_2025_02"),
            delimiter=policy.scan.delimiter,
            encoding=policy.scan.encoding,
        )
        seen: set[str] = set()
        for row in rows:
            normalized = {normalize_header(key): value for key, value in row.items()}
            owner = str(normalized.get("nombre_corto", "")).strip().upper()
            factor = _decimal(
                normalized.get("factor_licitacion_2025_02", ""),
                field="factor_licitacion_2025_02",
            )
            if not owner or owner in seen:
                allocation_errors.append(f"propietario duplicado o vacío: {owner!r}")
            seen.add(owner)
            if factor < 0 or factor > 1:
                allocation_errors.append(f"factor fuera de [0,1] para {owner}: {factor}")
        allocation_errors.extend(f"columna faltante: {field}" for field in missing)
    except (OSError, ValueError) as exc:
        rows = []
        allocation_errors.append(str(exc))
    checks.append(
        _check(
            "energy.allocation_factors",
            ValidationCategory.ENERGY,
            ValidationStatus.PASS if rows and not allocation_errors else ValidationStatus.FAIL,
            "Factores de asignación DX",
            "Los factores DX son únicos, finitos y pertenecen a [0,1]."
            if rows and not allocation_errors
            else "Los factores DX contienen errores o no pudieron leerse.",
            observed={"rows": len(rows), "errors": allocation_errors[: policy.scan.max_examples]},
            expected={"factor_range": "[0,1]", "duplicates": 0},
            sources=(paths.allocation_factors,),
            root=project.repo_root,
        )
    )

    for zone in (ZoneId.Z2, ZoneId.Z3):
        scan = scan_artifact_csv(
            paths.assigned_withdrawals_by_zone[zone],
            RetiroAsignadoIntervalV2,
            policy,
            row_validator=_assigned_validator(policy),
        )
        assigned_scans[zone] = scan
        ok = (
            scan.valid
            and scan.row_count > 0
            and scan.periods == {period.yyyymm}
            and scan.zones == {zone.value}
        )
        checks.append(
            _check(
                f"energy.assigned_withdrawals.{zone.value.lower()}",
                ValidationCategory.ENERGY,
                ValidationStatus.PASS if ok else ValidationStatus.FAIL,
                f"Retiros asignados {zone.value}",
                f"{scan.row_count:,} retiros asignados con identidad energética válida."
                if ok
                else "El artefacto de retiros asignados presenta errores.",
                observed={
                    "rows": scan.row_count,
                    "sampled_rows": scan.sampled_rows,
                    "invalid_rows": scan.invalid_rows,
                    "periods": sorted(scan.periods),
                    "zones": sorted(scan.zones),
                    "examples": scan.examples,
                },
                expected={"minimum_rows": 1, "period": period.yyyymm, "zone": zone.value},
                tolerance=str(policy.tolerances.energy_kwh_abs),
                sources=(paths.assigned_withdrawals_by_zone[zone],),
                root=project.repo_root,
            )
        )

    fr_errors: list[str] = []
    fr_groups: dict[str, Decimal] = defaultdict(lambda: Decimal("0"))
    try:
        fr_rows, missing = _scan_simple_table(
            paths.reference_factors,
            required=("barra_retiro_fr", "sistema", "Barra_Pto_Compra", "fr"),
            delimiter=policy.scan.delimiter,
            encoding=policy.scan.encoding,
        )
        fr_errors.extend(f"columna faltante: {field}" for field in missing)
        for row in fr_rows:
            normalized = {normalize_header(key): value for key, value in row.items()}
            withdrawal = str(normalized.get("barra_retiro_fr", "")).strip().upper()
            factor = _decimal(normalized.get("fr", ""), field="fr")
            if not withdrawal or factor <= 0:
                fr_errors.append(f"FR inválido para {withdrawal!r}: {factor}")
            fr_groups[withdrawal] += factor
        for withdrawal, total in fr_groups.items():
            if abs(total - Decimal("1")) > policy.tolerances.factor_sum_abs:
                fr_errors.append(f"suma FR {withdrawal}={total}")
    except (OSError, ValueError) as exc:
        fr_rows = []
        fr_errors.append(str(exc))
    checks.append(
        _check(
            "energy.reference_factors",
            ValidationCategory.ENERGY,
            ValidationStatus.PASS if fr_rows and not fr_errors else ValidationStatus.FAIL,
            "Cobertura y suma de factores de referenciación",
            "Cada barra de retiro distribuye exactamente 1 dentro de tolerancia."
            if fr_rows and not fr_errors
            else "Existen faltantes o sumas FR fuera de tolerancia.",
            observed={
                "rows": len(fr_rows),
                "withdrawal_bars": len(fr_groups),
                "errors": fr_errors[: policy.scan.max_examples],
            },
            expected={"sum_per_withdrawal": "1"},
            tolerance=str(policy.tolerances.factor_sum_abs),
            sources=(paths.reference_factors,),
            root=project.repo_root,
        )
    )

    loss_errors: list[str] = []
    systems: set[str] = set()
    try:
        loss_rows, missing = _scan_simple_table(
            paths.losses,
            required=("mes", "sistema", "factor_perdidas"),
            delimiter=policy.scan.delimiter,
            encoding=policy.scan.encoding,
        )
        loss_errors.extend(f"columna faltante: {field}" for field in missing)
        for row in loss_rows:
            normalized = {normalize_header(key): value for key, value in row.items()}
            system = str(normalized.get("sistema", "")).strip().upper()
            factor = _decimal(normalized.get("factor_perdidas", ""), field="factor_perdidas")
            month = str(normalized.get("mes", "")).replace("-", "")[:6]
            if system in systems or not system:
                loss_errors.append(f"sistema duplicado o vacío: {system!r}")
            systems.add(system)
            if factor <= 0:
                loss_errors.append(f"factor de pérdidas no positivo: {system}={factor}")
            if month != period.yyyymm:
                loss_errors.append(f"mes de pérdidas {month} != {period.yyyymm}")
    except (OSError, ValueError) as exc:
        loss_rows = []
        loss_errors.append(str(exc))
    checks.append(
        _check(
            "energy.loss_factors",
            ValidationCategory.ENERGY,
            ValidationStatus.PASS if loss_rows and not loss_errors else ValidationStatus.FAIL,
            "Factores mensuales de pérdidas",
            "Los factores de pérdidas son únicos, positivos y del período."
            if loss_rows and not loss_errors
            else "Los factores de pérdidas contienen errores.",
            observed={"rows": len(loss_rows), "systems": sorted(systems), "errors": loss_errors},
            expected={"period": period.yyyymm, "positive": True, "duplicates": 0},
            sources=(paths.losses,),
            root=project.repo_root,
        )
    )

    modulation = project.modulation_factors(period)
    modulation_keys = {item.canonical_key for item in modulation}
    offer_missing = [
        point.official_bar_name
        for point in project.contract.offer_points
        if (point.official_bar_name.upper(), point.tension_kv) not in modulation_keys
    ]
    checks.append(
        _check(
            "energy.modulation",
            ValidationCategory.ENERGY,
            ValidationStatus.PASS if not offer_missing else ValidationStatus.FAIL,
            "Factores de modulación",
            "Los puntos de oferta tienen factor de modulación positivo."
            if not offer_missing
            else "Faltan factores de modulación en puntos de oferta.",
            observed={"factor_count": len(modulation), "missing_offer_points": offer_missing},
            expected={"missing_offer_points": []},
            sources=(paths.modulation_dataset,),
            root=project.repo_root,
        )
    )

    for zone in (ZoneId.Z2, ZoneId.Z3):
        scan = scan_artifact_csv(
            paths.purchase_energy_by_zone[zone],
            EnergiaPuntoCompraIntervalV2,
            policy,
            key_fields=("zona", "barra_punto_compra", "intervalo_operacional"),
        )
        ok = (
            scan.valid
            and scan.row_count > 0
            and scan.periods == {period.yyyymm}
            and scan.zones == {zone.value}
        )
        checks.append(
            _check(
                f"energy.purchase_point.{zone.value.lower()}",
                ValidationCategory.ENERGY,
                ValidationStatus.PASS if ok else ValidationStatus.FAIL,
                f"Energía en puntos de compra {zone.value}",
                f"{scan.row_count:,} filas canónicas de energía en puntos de compra."
                if ok
                else "El artefacto de energía en punto de compra presenta errores.",
                observed={
                    "rows": scan.row_count,
                    "sampled_rows": scan.sampled_rows,
                    "invalid_rows": scan.invalid_rows,
                    "duplicate_keys": scan.duplicate_keys,
                    "examples": scan.examples,
                },
                expected={"minimum_rows": 1, "period": period.yyyymm, "zone": zone.value},
                sources=(paths.purchase_energy_by_zone[zone],),
                root=project.repo_root,
            )
        )
    return checks, assigned_scans


def _validate_calendar(
    project: ProjectConfiguration,
    paths: MonthlyPaths,
    period: Period,
    ma_scans: Mapping[ZoneId, ArtifactScanResult],
) -> list[ValidationCheck]:
    profile = project.expected_calendar_profile(period)
    expected_intervals = _required_int(profile, "expected_15min_intervals_per_zone")
    expected_hours = _required_int(profile, "expected_operational_hours")
    ma_counts = {zone.value: len(scan.interval_keys) for zone, scan in ma_scans.items()}
    ma_ok = all(count == expected_intervals for count in ma_counts.values())

    hour_scan = scan_artifact_csv(
        paths.dvc_hour,
        DVCHourV2,
        project.validation,
        key_fields=("fecha_operacional", "hora_operacional"),
        validate_all_rows=True,
    )
    hours_ok = (
        hour_scan.valid
        and hour_scan.row_count == expected_hours
        and hour_scan.duplicate_keys == 0
        and hour_scan.periods == {period.yyyymm}
    )
    return [
        _check(
            "calendar.interval_coverage",
            ValidationCategory.CALENDAR,
            ValidationStatus.PASS if ma_ok else ValidationStatus.FAIL,
            "Cobertura quinceminutal operacional",
            "Cada zona contiene todos los intervalos operacionales esperados."
            if ma_ok
            else "La cobertura quinceminutal no coincide con el calendario.",
            observed={"by_zone": ma_counts},
            expected={"per_zone": expected_intervals},
            sources=tuple(paths.ma_by_zone.values()),
            root=project.repo_root,
        ),
        _check(
            "calendar.hour_coverage",
            ValidationCategory.CALENDAR,
            ValidationStatus.PASS if hours_ok else ValidationStatus.FAIL,
            "Cobertura horaria operacional",
            f"DVC horario contiene {hour_scan.row_count:,} horas sin duplicados."
            if hours_ok
            else "La cobertura horaria presenta faltantes, duplicados o errores.",
            observed={
                "rows": hour_scan.row_count,
                "duplicates": hour_scan.duplicate_keys,
                "invalid_rows": hour_scan.invalid_rows,
                "profile": profile,
                "examples": hour_scan.examples,
            },
            expected={"hours": expected_hours, "duplicates": 0},
            sources=(paths.dvc_hour,),
            root=project.repo_root,
        ),
    ]


def _hour_key(row: Mapping[str, str]) -> tuple[str, int]:
    return str(row["fecha_operacional"]), int(row["hora_operacional"])


def _validate_dvc(
    project: ProjectConfiguration,
    paths: MonthlyPaths,
    period: Period,
) -> list[ValidationCheck]:
    policy = project.validation
    aggregates: dict[tuple[str, int], dict[str, Decimal | int]] = defaultdict(
        lambda: {
            "energy_z2": Decimal("0"),
            "energy_z3": Decimal("0"),
            "dvc_z2": Decimal("0"),
            "dvc_z3": Decimal("0"),
            "intervals_z2": 0,
            "intervals_z3": 0,
        }
    )

    dvc_row_validator = _dvc_validator(project)

    def validate_and_aggregate(row: Mapping[str, str], row_number: int) -> str | None:
        error = dvc_row_validator(row, row_number)
        try:
            key = _hour_key(row)
            zone = str(row["zona"]).upper()
            energy = _decimal(row["energia_equivalente_mwh"], field="energia_equivalente_mwh")
            dvc = _decimal(row["dvc_usd"], field="dvc_usd")
            if zone == ZoneId.Z2.value:
                aggregates[key]["energy_z2"] = Decimal(str(aggregates[key]["energy_z2"])) + energy
                aggregates[key]["dvc_z2"] = Decimal(str(aggregates[key]["dvc_z2"])) + dvc
                aggregates[key]["intervals_z2"] = int(aggregates[key]["intervals_z2"]) + 1
            elif zone == ZoneId.Z3.value:
                aggregates[key]["energy_z3"] = Decimal(str(aggregates[key]["energy_z3"])) + energy
                aggregates[key]["dvc_z3"] = Decimal(str(aggregates[key]["dvc_z3"])) + dvc
                aggregates[key]["intervals_z3"] = int(aggregates[key]["intervals_z3"]) + 1
            else:
                return f"zona inválida: {zone!r}"
        except (KeyError, TypeError, ValueError) as exc:
            return error or str(exc)
        return error

    interval_scan = scan_artifact_csv(
        paths.dvc_interval,
        DVCIntervalV2,
        policy,
        key_fields=("zona", "barra_punto_compra", "intervalo_operacional"),
        row_validator=validate_and_aggregate,
    )
    interval_ok = (
        interval_scan.valid
        and interval_scan.row_count > 0
        and interval_scan.duplicate_keys == 0
        and interval_scan.periods == {period.yyyymm}
        and interval_scan.zones == {ZoneId.Z2.value, ZoneId.Z3.value}
    )
    checks = [
        _check(
            "dvc.interval_identity",
            ValidationCategory.DVC,
            ValidationStatus.PASS if interval_ok else ValidationStatus.FAIL,
            "Identidad DVC quinceminutal",
            f"{interval_scan.row_count:,} filas verifican Eeq, modulación y DVC15."
            if interval_ok
            else "El DVC 15min presenta errores de identidad, schema o duplicados.",
            observed={
                "rows": interval_scan.row_count,
                "sampled_rows": interval_scan.sampled_rows,
                "invalid_rows": interval_scan.invalid_rows,
                "duplicate_keys": interval_scan.duplicate_keys,
                "periods": sorted(interval_scan.periods),
                "zones": sorted(interval_scan.zones),
                "examples": interval_scan.examples,
            },
            expected={"minimum_rows": 1, "duplicates": 0, "zones": ["Z2", "Z3"]},
            tolerance=str(policy.tolerances.dvc_usd_abs),
            sources=(paths.dvc_interval,),
            root=project.repo_root,
        )
    ]

    hourly_errors: list[str] = []
    monthly = {
        "energy_z2": Decimal("0"),
        "energy_z3": Decimal("0"),
        "dvc_z2": Decimal("0"),
        "dvc_z3": Decimal("0"),
    }
    hour_rows = 0
    try:
        with paths.dvc_hour.open(
            "r",
            encoding=csv_encoding(policy.scan.encoding),
            errors="strict",
            newline="",
        ) as stream:
            reader = csv.DictReader(stream, delimiter=policy.scan.delimiter)
            if tuple(reader.fieldnames or ()) != DVCHourV2.csv_fields():
                hourly_errors.append("encabezado DVC horario incompatible")
            else:
                for row_number, row in enumerate(reader, start=2):
                    hour_rows += 1
                    try:
                        record = DVCHourV2.model_validate(dict(row))
                        key = (record.fecha_operacional.isoformat(), record.hora_operacional)
                        expected = aggregates.get(key)
                        if expected is None:
                            hourly_errors.append(f"hora sin DVC 15min: {key}")
                            continue
                        comparisons = (
                            (
                                record.energia_equivalente_z2_mwh,
                                Decimal(str(expected["energy_z2"])),
                                policy.tolerances.energy_mwh_abs,
                                "energía Z2",
                            ),
                            (
                                record.energia_equivalente_z3_mwh,
                                Decimal(str(expected["energy_z3"])),
                                policy.tolerances.energy_mwh_abs,
                                "energía Z3",
                            ),
                            (
                                record.dvc_z2_usd,
                                Decimal(str(expected["dvc_z2"])),
                                policy.tolerances.dvc_usd_abs,
                                "DVC Z2",
                            ),
                            (
                                record.dvc_z3_usd,
                                Decimal(str(expected["dvc_z3"])),
                                policy.tolerances.dvc_usd_abs,
                                "DVC Z3",
                            ),
                        )
                        for observed, expected_value, tolerance, label in comparisons:
                            if abs(observed - expected_value) > tolerance:
                                hourly_errors.append(
                                    f"fila {row_number}: {label} horario no concilia"
                                )
                        monthly["energy_z2"] += record.energia_equivalente_z2_mwh
                        monthly["energy_z3"] += record.energia_equivalente_z3_mwh
                        monthly["dvc_z2"] += record.dvc_z2_usd
                        monthly["dvc_z3"] += record.dvc_z3_usd
                    except (TypeError, ValueError) as exc:
                        hourly_errors.append(f"fila {row_number}: {exc}")
                    if len(hourly_errors) >= policy.scan.max_examples:
                        break
    except OSError as exc:
        hourly_errors.append(str(exc))
    expected_hours = _required_int(
        project.expected_calendar_profile(period), "expected_operational_hours"
    )
    hourly_ok = (
        not hourly_errors and hour_rows == expected_hours and len(aggregates) == expected_hours
    )
    checks.append(
        _check(
            "dvc.hour_reconciliation",
            ValidationCategory.DVC,
            ValidationStatus.PASS if hourly_ok else ValidationStatus.FAIL,
            "Conciliación DVC 15min a hora",
            "La suma de intervalos concilia con cada hora operacional."
            if hourly_ok
            else "La consolidación horaria no concilia con DVC 15min.",
            observed={
                "hour_rows": hour_rows,
                "aggregated_hours": len(aggregates),
                "errors": hourly_errors,
            },
            expected={"hours": expected_hours},
            tolerance=str(policy.tolerances.dvc_usd_abs),
            sources=(paths.dvc_interval, paths.dvc_hour),
            root=project.repo_root,
        )
    )

    summary_errors: list[str] = []
    try:
        summary = _read_json(paths.dvc_summary)
        metrics = summary.get("metrics", {})
        if not isinstance(metrics, Mapping):
            raise ValueError("metrics no es un objeto")
        aliases = {
            "energy_z2": ("energia_eq_z2_mwh", "energia_equivalente_z2_mwh"),
            "energy_z3": ("energia_eq_z3_mwh", "energia_equivalente_z3_mwh"),
            "dvc_z2": ("DVC_zona2_usd", "dvc_z2_usd"),
            "dvc_z3": ("DVC_zona3_usd", "dvc_z3_usd"),
        }
        for metric_key, candidates in aliases.items():
            raw: object | None = None
            for candidate in candidates:
                if candidate in metrics:
                    raw = metrics[candidate]
                    break
            if raw is None:
                summary_errors.append(f"falta métrica {candidates[0]}")
                continue
            observed = _decimal(raw, field=candidates[0])
            tolerance = (
                policy.tolerances.energy_mwh_abs
                if metric_key.startswith("energy")
                else policy.tolerances.dvc_usd_abs
            )
            if abs(observed - monthly[metric_key]) > tolerance:
                summary_errors.append(
                    f"{candidates[0]}={observed} no concilia con {monthly[metric_key]}"
                )
        dvc_total = monthly["dvc_z2"] + monthly["dvc_z3"]
        energy_total = monthly["energy_z2"] + monthly["energy_z3"]
    except (OSError, ValueError) as exc:
        summary = {}
        dvc_total = Decimal("0")
        energy_total = Decimal("0")
        summary_errors.append(str(exc))
    checks.append(
        _check(
            "dvc.monthly_reconciliation",
            ValidationCategory.DVC,
            ValidationStatus.PASS if not summary_errors else ValidationStatus.FAIL,
            "Conciliación mensual y por zona",
            "DVC mensual, energía equivalente y suma Z2+Z3 concilian."
            if not summary_errors
            else "El resumen mensual no concilia con los artefactos canónicos.",
            observed={
                "energy_z2_mwh": str(monthly["energy_z2"]),
                "energy_z3_mwh": str(monthly["energy_z3"]),
                "energy_total_mwh": str(energy_total),
                "dvc_z2_usd": str(monthly["dvc_z2"]),
                "dvc_z3_usd": str(monthly["dvc_z3"]),
                "dvc_total_usd": str(dvc_total),
                "errors": summary_errors,
            },
            expected={"zone_total_identity": "total = Z2 + Z3"},
            tolerance=str(policy.tolerances.dvc_usd_abs),
            sources=(paths.dvc_hour, paths.dvc_summary),
            root=project.repo_root,
        )
    )

    contractual_errors: list[str] = []
    contractual_observed: dict[str, Any] = {}
    try:
        reconciliation = _read_json(paths.dvc_contract_reconciliation)
        contractual_observed = dict(reconciliation)
        if str(reconciliation.get("status", "FAIL")).upper() != "PASS":
            contractual_errors.append("status contractual distinto de PASS")
        issues = reconciliation.get("issues", [])
        if not isinstance(issues, list):
            contractual_errors.append("issues contractual no es una lista")
        elif issues:
            contractual_errors.extend(str(item) for item in issues[: policy.scan.max_examples])
        energy_delta = _decimal(
            reconciliation.get("equivalent_energy_delta_mwh", "0"),
            field="equivalent_energy_delta_mwh",
        )
        dvc_delta = _decimal(
            reconciliation.get("dvc_delta_usd", "0"),
            field="dvc_delta_usd",
        )
        if abs(energy_delta) > policy.tolerances.energy_mwh_abs:
            contractual_errors.append(f"delta energía contractual={energy_delta} supera tolerancia")
        if abs(dvc_delta) > policy.tolerances.dvc_usd_abs:
            contractual_errors.append(f"delta DVC contractual={dvc_delta} supera tolerancia")
    except (OSError, ValueError) as exc:
        contractual_errors.append(str(exc))

    checks.append(
        _check(
            "dvc.contractual_cne_reconciliation",
            ValidationCategory.DVC,
            ValidationStatus.PASS if not contractual_errors else ValidationStatus.FAIL,
            "Conciliación contractual CNE",
            (
                "El detalle CNE concilia con los artefactos agregados v2."
                if not contractual_errors
                else "El detalle CNE no concilia con los artefactos agregados v2."
            ),
            observed={**contractual_observed, "validation_errors": contractual_errors},
            expected={"status": "PASS", "issues": []},
            tolerance=(
                f"energía={policy.tolerances.energy_mwh_abs}; DVC={policy.tolerances.dvc_usd_abs}"
            ),
            sources=(
                paths.dvc_contract_interval,
                paths.dvc_contract_summary_json,
                paths.dvc_contract_reconciliation,
            ),
            root=project.repo_root,
        )
    )
    return checks


def _artifact_set_sha256(paths: MonthlyPaths) -> str:
    candidates = (
        *paths.ma_by_zone.values(),
        paths.ma_manifest,
        paths.allocation_factors,
        paths.contract_portions,
        paths.contract_portions_manifest,
        *paths.assigned_withdrawals_by_zone.values(),
        *paths.assigned_withdrawals_contract_by_zone.values(),
        paths.assigned_withdrawals_contract_manifest,
        paths.reference_factors,
        paths.losses,
        *paths.purchase_energy_by_zone.values(),
        *paths.purchase_energy_contract_by_zone.values(),
        paths.purchase_energy_contract_manifest,
        paths.dvc_interval,
        paths.dvc_hour,
        paths.dvc_summary,
        paths.dvc_manifest,
        paths.dvc_contract_interval,
        paths.dvc_contract_summary_csv,
        paths.dvc_contract_summary_json,
        paths.dvc_contract_reconciliation,
        paths.dvc_contract_manifest,
    )
    rows = [
        f"{path.name}\0{path.stat().st_size}\0{sha256_file(path)}"
        for path in sorted(
            (item for item in candidates if item.is_file()), key=lambda item: item.as_posix()
        )
    ]
    return sha256_text("\n".join(rows) + "\n")


def _scan_metrics(*groups: Mapping[ZoneId, ArtifactScanResult]) -> tuple[int, float]:
    scans = [scan for group in groups for scan in group.values()]
    return sum(scan.row_count for scan in scans), sum(scan.elapsed_seconds for scan in scans)


def build_formal_validation_report(
    project: ProjectConfiguration,
    period: str | Period,
    paths: MonthlyPaths,
    *,
    run_id: str | None = None,
    runtime: ValidationRuntimeContext | None = None,
) -> ValidationReport:
    """Ejecuta controles formales sobre la corrida productiva seleccionada."""

    started = perf_counter()
    parsed = parse_period(period)
    checks: list[ValidationCheck] = []
    checks.extend(_validate_inputs(project, paths, parsed))
    checks.extend(_validate_contract(project, parsed))
    price_checks, ma_scans = _validate_price_ma(project, paths, parsed)
    checks.extend(price_checks)
    energy_checks, energy_scans = _validate_energy(project, paths, parsed)
    checks.extend(energy_checks)
    checks.extend(_validate_calendar(project, paths, parsed, ma_scans))
    checks.extend(_validate_dvc(project, paths, parsed))

    context = runtime or ValidationRuntimeContext()
    checks.append(
        _runtime_check(
            "performance.gate",
            ValidationCategory.PERFORMANCE,
            "Presupuesto de rendimiento",
            context.performance_gate,
            root=project.repo_root,
        )
    )
    checks.append(
        _runtime_check(
            "run_integrity.preseal_eligibility",
            ValidationCategory.RUN_INTEGRITY,
            "Elegibilidad previa al sellado",
            context.preseal_integrity,
            root=project.repo_root,
        )
    )

    checks_tuple = tuple(checks)
    status = derive_validation_status(checks_tuple)
    formal_accepted = project.validation.accepts(status)
    performance_passed = (
        None
        if context.performance_gate is None
        else str(context.performance_gate.get("status", "FAIL")).upper() == "PASS"
    )
    clean_run = context.clean_run
    preseal_eligible = (
        formal_accepted
        and (not project.validation.require_performance_gate or performance_passed is True)
        and (not project.validation.require_clean_run or clean_run is True)
    )
    reasons: list[str] = []
    if not formal_accepted:
        reasons.append(f"formal_status={status.value}")
    if project.validation.require_performance_gate and performance_passed is not True:
        reasons.append("performance_gate_not_passed")
    if project.validation.require_clean_run and clean_run is not True:
        reasons.append("clean_run_not_confirmed")
    rows_scanned, scan_seconds = _scan_metrics(ma_scans, energy_scans)
    duration = perf_counter() - started
    rows_per_second = rows_scanned / scan_seconds if scan_seconds > 0 else None
    report_id = (
        f"validation-{project.contract.contract_id}-{parsed.yyyymm}-{run_id}"
        if run_id
        else f"validation-{project.contract.contract_id}-{parsed.yyyymm}"
    )
    return ValidationReport(
        report_id=report_id,
        contract_id=project.contract.contract_id,
        tender_id=project.tender.tender_id,
        period=parsed.yyyymm,
        run_id=run_id,
        generated_at_utc=utc_now_iso(),
        status=status,
        policy_id=project.validation.policy_id,
        policy_sha256=sha256_file(project.validation_path),
        artifact_set_sha256=_artifact_set_sha256(paths),
        duration_seconds=duration,
        rows_scanned=rows_scanned,
        rows_per_second=rows_per_second,
        checks=checks_tuple,
        summary=summarize_checks(checks_tuple),
        decision=ValidationDecision(
            preseal_eligible=preseal_eligible,
            formal_status_accepted=formal_accepted,
            performance_gate_passed=performance_passed,
            clean_run=clean_run,
            postseal_verification_status="PENDING",
            publishable=False,
            reasons=tuple(reasons),
        ),
        performance_gate=(
            None if context.performance_gate is None else dict(context.performance_gate)
        ),
    )


def run_formal_validation(
    project: ProjectConfiguration,
    period: str | Period,
    paths: MonthlyPaths,
    *,
    run_id: str | None = None,
    runtime: ValidationRuntimeContext | None = None,
    output_dir: Path | None = None,
    portable_root: Path | None = None,
) -> ValidationReport:
    """Construye y persiste JSON, CSV y Excel del framework de controles."""

    report = build_formal_validation_report(
        project,
        period,
        paths,
        run_id=run_id,
        runtime=runtime,
    )
    destination = output_dir or paths.controls_report.parent
    return write_validation_report(
        report,
        destination,
        portable_root=portable_root or destination,
    )


__all__ = [
    "ValidationRuntimeContext",
    "build_formal_validation_report",
    "run_formal_validation",
]
