"""Validación integral de la configuración contractual y sus referencias."""

from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal

from pydantic import ValidationError

from ..domain.contract import ZoneId
from ..domain.packages import ExternalPackageConfig
from ..domain.period import Period
from ..domain.reference_data import CpiObservation
from ..infrastructure.hashing import sha256_file
from .configuration_consistency import runtime_compatibility_check, tender_contract_checks
from .contract_allocation_service import (
    load_contractual_dimension_catalog,
    validate_contractual_catalog,
)
from .project_configuration import load_project_configuration

CheckStatus = Literal["PASS", "WARNING", "FAIL"]


@dataclass(frozen=True, slots=True)
class ConfigurationCheck:
    """Resultado verificable de una regla de configuración."""

    check_id: str
    status: CheckStatus
    message: str
    details: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ConfigurationValidationReport:
    """Informe de validación consumible por CLI y automatización."""

    status: CheckStatus
    contract_id: str
    contract_path: str
    checks: tuple[ConfigurationCheck, ...]
    summary: dict[str, Any]

    @property
    def passed(self) -> bool:
        return self.status != "FAIL"

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "contract_id": self.contract_id,
            "contract_path": self.contract_path,
            "checks": [check.to_dict() for check in self.checks],
            "summary": self.summary,
        }


def _month_sequence(start: date, end: date) -> tuple[Period, ...]:
    months: list[Period] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        months.append(Period(year, month))
        if month == 12:
            year += 1
            month = 1
        else:
            month += 1
    return tuple(months)


def _shift_month(period: Period, offset: int) -> Period:
    absolute = period.year * 12 + (period.month - 1) + offset
    year, zero_based_month = divmod(absolute, 12)
    return Period(year, zero_based_month + 1)


def _cpi_window_for_price_period(
    period: Period,
    *,
    lag_months: int,
    window_months: int,
) -> tuple[Period, ...]:
    anchor = _shift_month(period, -lag_months)
    start = _shift_month(anchor, -(window_months - 1))
    return tuple(_shift_month(start, index) for index in range(window_months))


def _observations_by_period(
    observations: tuple[CpiObservation, ...],
) -> dict[str, CpiObservation]:
    return {Period(item.month.year, item.month.month).yyyymm: item for item in observations}


def validate_project_configuration(
    start: Path | None = None,
    *,
    contract_path: Path | None = None,
) -> ConfigurationValidationReport:
    """Valida configuración, vigencias, integridad y cobertura operativa."""

    project = load_project_configuration(start, contract_path=contract_path)
    contract = project.contract
    checks: list[ConfigurationCheck] = []

    thresholds = contract.thresholds
    checks.append(
        ConfigurationCheck(
            check_id="contract.coefficients",
            status="PASS",
            message="Los coeficientes de indexación suman exactamente 1.",
            details={
                "a1": str(contract.indexation.coefficient_a1),
                "a2": str(contract.indexation.coefficient_a2),
            },
        )
    )
    checks.append(
        ConfigurationCheck(
            check_id="contract.ma_thresholds",
            status="PASS",
            message="Los umbrales MA fueron derivados desde PMMe y multiplicadores.",
            details={
                "pmme_usd_mwh": str(contract.ma.pmme_usd_mwh),
                "lower_cap_usd_mwh": str(thresholds.lower_cap_usd_mwh),
                "lower_trigger_usd_mwh": str(thresholds.lower_trigger_usd_mwh),
                "upper_trigger_usd_mwh": str(thresholds.upper_trigger_usd_mwh),
                "upper_cap_usd_mwh": str(thresholds.upper_cap_usd_mwh),
            },
        )
    )

    cpi_observations = project.cpi_observations()
    cpi_by_period = _observations_by_period(cpi_observations)
    base_periods = _month_sequence(
        contract.indexation.base_window_start,
        contract.indexation.base_window_end,
    )
    missing_base = [period.yyyymm for period in base_periods if period.yyyymm not in cpi_by_period]
    checks.append(
        ConfigurationCheck(
            check_id="cpi.base_window",
            status="FAIL" if missing_base else "PASS",
            message=(
                "La ventana CPI base está completa."
                if not missing_base
                else "La ventana CPI base tiene observaciones faltantes."
            ),
            details={
                "expected_months": [period.yyyymm for period in base_periods],
                "missing_months": missing_base,
                "record_count": len(cpi_observations),
                "dataset_sha256": project.cpi_dataset.sha256,
            },
        )
    )

    supply_periods = _month_sequence(contract.supply_start, contract.supply_end)
    calculable_periods: list[str] = []
    non_calculable_periods: dict[str, list[str]] = {}
    for period in supply_periods:
        window = _cpi_window_for_price_period(
            period,
            lag_months=contract.indexation.lag_months,
            window_months=contract.indexation.window_months,
        )
        missing = [item.yyyymm for item in window if item.yyyymm not in cpi_by_period]
        if missing:
            non_calculable_periods[period.yyyymm] = missing
        else:
            calculable_periods.append(period.yyyymm)
    checks.append(
        ConfigurationCheck(
            check_id="cpi.supply_coverage",
            status="WARNING" if non_calculable_periods else "PASS",
            message=(
                "La serie CPI permite calcular todo el período de suministro."
                if not non_calculable_periods
                else "La serie CPI aún no cubre todos los meses futuros del suministro."
            ),
            details={
                "calculable_periods": calculable_periods,
                "pending_periods": non_calculable_periods,
            },
        )
    )

    calendar_profiles: dict[str, dict[str, object]] = {}
    for period in supply_periods:
        calendar_profiles[period.yyyymm] = project.expected_calendar_profile(period)
    checks.append(
        ConfigurationCheck(
            check_id="calendar.supply_coverage",
            status="PASS",
            message="El calendario operacional cubre todo el período de suministro.",
            details={
                "period_count": len(calendar_profiles),
                "exceptional_periods": {
                    key: profile["expected_day_hour_distribution"]
                    for key, profile in calendar_profiles.items()
                    if profile["profile"] != "standard_month"
                },
            },
        )
    )

    modulation_selection: dict[str, str] = {}
    modulation_hashes: dict[str, str] = {}
    modulation_missing_offer_points: dict[str, list[str]] = {}
    loaded_datasets: set[str] = set()
    for period in supply_periods:
        dataset = project.modulation_dataset(period)
        modulation_selection[period.yyyymm] = dataset.dataset_id
        if dataset.dataset_id in loaded_datasets:
            continue
        loaded_datasets.add(dataset.dataset_id)
        factors = project.modulation_factors(period)
        factor_keys = {item.canonical_key for item in factors}
        missing_offer_points = []
        for zone in (ZoneId.Z2, ZoneId.Z3):
            point = project.offer_point(zone)
            expected_key = (point.official_bar_name.upper(), point.tension_kv)
            if expected_key not in factor_keys:
                missing_offer_points.append(
                    f"{point.official_bar_name} {point.tension_kv} kV ({zone.value})"
                )
        if missing_offer_points:
            modulation_missing_offer_points[dataset.dataset_id] = missing_offer_points
        modulation_hashes[dataset.dataset_id] = dataset.sha256
    checks.append(
        ConfigurationCheck(
            check_id="modulation.validity_coverage",
            status="FAIL" if modulation_missing_offer_points else "PASS",
            message=(
                "La modulación tiene vigencia única y puntos de oferta para todo el suministro."
                if not modulation_missing_offer_points
                else "Una tabla de modulación no contiene todos los puntos de oferta."
            ),
            details={
                "selection_by_period": modulation_selection,
                "dataset_sha256": modulation_hashes,
                "missing_offer_points": modulation_missing_offer_points,
            },
        )
    )

    for formal_check in (
        *tender_contract_checks(project.tender, contract),
        runtime_compatibility_check(project.tender, project.validation.runtime),
    ):
        checks.append(
            ConfigurationCheck(
                check_id=formal_check.check_id,
                status=formal_check.status.value,
                message=formal_check.message,
                details={
                    "observed": formal_check.observed,
                    "expected": formal_check.expected,
                },
            )
        )

    workflow_paths = {
        key: (project.repo_root / value).resolve()
        for key, value in contract.workflow.as_mapping().items()
    }
    missing_workflow_paths = [
        path.relative_to(project.repo_root).as_posix()
        for path in workflow_paths.values()
        if not path.is_file()
    ]
    checks.append(
        ConfigurationCheck(
            check_id="workflow.configuration_files",
            status="FAIL" if missing_workflow_paths else "PASS",
            message=(
                "Las configuraciones del flujo mensual están disponibles."
                if not missing_workflow_paths
                else "Faltan configuraciones declaradas por el flujo mensual."
            ),
            details={"missing": missing_workflow_paths},
        )
    )

    contractual_source = project.tender.data_source("contractual_dimensions")
    owners_source = project.tender.data_source("owners_master")
    contractual_dimensions_path = (project.repo_root / contractual_source.path).resolve()
    legacy_owners_path = (project.repo_root / owners_source.path).resolve()
    contractual_error: str | None = None
    contractual_summary: dict[str, Any] | None = None
    try:
        catalog = load_contractual_dimension_catalog(
            contractual_dimensions_path,
            contract_id=contract.contract_id,
        )
        contractual_summary = validate_contractual_catalog(
            catalog,
            tender=project.tender,
            contract=contract,
            legacy_owners_path=legacy_owners_path,
        ).to_dict()
    except (OSError, ValidationError, ValueError) as exc:
        contractual_error = str(exc)
    checks.append(
        ConfigurationCheck(
            check_id="dvc.contractual_dimensions",
            status="FAIL" if contractual_error else "PASS",
            message=(
                "El maestro contractual CNE cubre propietarios, bloques y métodos."
                if contractual_error is None
                else "El maestro contractual CNE es inválido o está incompleto."
            ),
            details={
                "path": contractual_source.path,
                "schema_id": contractual_source.schema_id,
                "summary": contractual_summary,
                "error": contractual_error,
            },
        )
    )

    package_config_path = project.repo_root / "config" / "external_package.toml"
    package_error: str | None = None
    try:
        if not package_config_path.is_file():
            raise FileNotFoundError(package_config_path)
        ExternalPackageConfig.model_validate(
            tomllib.loads(package_config_path.read_text(encoding="utf-8"))
        )
    except (OSError, tomllib.TOMLDecodeError, ValidationError, ValueError) as exc:
        package_error = str(exc)
    checks.append(
        ConfigurationCheck(
            check_id="package.external_configuration",
            status="FAIL" if package_error else "PASS",
            message=(
                "La configuración del paquete oficial único es válida."
                if package_error is None
                else "La configuración del paquete oficial es inválida o está ausente."
            ),
            details={
                "path": package_config_path.relative_to(project.repo_root).as_posix(),
                "error": package_error,
            },
        )
    )

    source_hashes = {
        "contract": sha256_file(project.contract_path),
        "calendar": sha256_file(project.calendar_path),
        "cpi_registry": sha256_file(project.cpi_registry_path),
        "modulation_registry": sha256_file(project.modulation_registry_path),
        "tender_specification": sha256_file(project.tender_path),
        "validation_policy": sha256_file(project.validation_path),
        **(
            {"contractual_dimensions": sha256_file(contractual_dimensions_path)}
            if contractual_dimensions_path.is_file()
            else {}
        ),
        **(
            {"external_package": sha256_file(package_config_path)}
            if package_config_path.is_file()
            else {}
        ),
        "cpi_dataset": project.cpi_dataset.sha256,
        **{f"modulation_dataset:{key}": value for key, value in modulation_hashes.items()},
        **{
            f"workflow:{key}": sha256_file(path)
            for key, path in workflow_paths.items()
            if path.is_file()
        },
    }
    checks.append(
        ConfigurationCheck(
            check_id="configuration.integrity",
            status="PASS",
            message="Configuraciones y datasets de referencia superaron validación e integridad.",
            details={"sha256": source_hashes},
        )
    )

    status: CheckStatus = "PASS"
    if any(item.status == "FAIL" for item in checks):
        status = "FAIL"
    elif any(item.status == "WARNING" for item in checks):
        status = "WARNING"

    summary = {
        "contract_name": contract.name,
        "supplier": contract.supplier_name,
        "supply_period": {
            "start": contract.supply_start.isoformat(),
            "end": contract.supply_end.isoformat(),
        },
        "price_base_usd_mwh": str(contract.price_base_usd_mwh),
        "pmme_usd_mwh": str(contract.ma.pmme_usd_mwh),
        "thresholds_usd_mwh": {
            "0.3x": str(thresholds.lower_cap_usd_mwh),
            "0.5x": str(thresholds.lower_trigger_usd_mwh),
            "1.5x": str(thresholds.upper_trigger_usd_mwh),
            "1.7x": str(thresholds.upper_cap_usd_mwh),
        },
        "offer_points": {
            zone.value: {
                "source_bar_name": project.offer_point(zone).source_bar_name,
                "official_bar_name": project.offer_point(zone).official_bar_name,
                "modulation_bar_name": project.offer_point(zone).modulation_bar_name,
                "tension_kv": project.offer_point(zone).tension_kv,
            }
            for zone in (ZoneId.Z2, ZoneId.Z3)
        },
        "latest_cpi_month": max(item.month for item in cpi_observations).isoformat(),
        "latest_calculable_price_period": calculable_periods[-1] if calculable_periods else None,
    }
    return ConfigurationValidationReport(
        status=status,
        contract_id=contract.contract_id,
        contract_path=str(project.contract_path),
        checks=tuple(checks),
        summary=summary,
    )


__all__ = [
    "ConfigurationCheck",
    "ConfigurationValidationReport",
    "validate_project_configuration",
]
