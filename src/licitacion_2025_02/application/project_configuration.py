"""Agregado de configuración tipada requerido por la aplicación."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..domain.calendar_config import OperationalCalendarConfig
from ..domain.contract import ContractConfig, OfferPointConfig, ZoneId
from ..domain.period import Period
from ..domain.reference_data import (
    CpiDatasetConfig,
    CpiObservation,
    ModulationDatasetConfig,
    ModulationFactor,
    ModulationRegistry,
)
from ..domain.tender import TenderSpecification
from ..domain.validation import ValidationPolicy
from ..infrastructure.paths import find_project_root
from ..infrastructure.project_config import (
    load_contract_config,
    load_cpi_dataset_config,
    load_modulation_registry,
    load_operational_calendar_config,
    load_tender_specification,
    load_validation_policy,
)
from ..infrastructure.reference_repository import (
    load_cpi_observations,
    load_modulation_factors,
)

DEFAULT_CONTRACT_PATH = Path("config/contracts/licitacion_2025_02.toml")


@dataclass(frozen=True, slots=True)
class ProjectConfiguration:
    """Configuración validada y datasets oficiales disponibles para una ejecución."""

    repo_root: Path
    contract_path: Path
    calendar_path: Path
    cpi_registry_path: Path
    modulation_registry_path: Path
    tender_path: Path
    validation_path: Path
    contract: ContractConfig
    calendar: OperationalCalendarConfig
    cpi_dataset: CpiDatasetConfig
    modulation_registry: ModulationRegistry
    tender: TenderSpecification
    validation: ValidationPolicy

    def offer_point(self, zone: ZoneId | str) -> OfferPointConfig:
        return self.contract.offer_point(zone)

    def expected_calendar_profile(self, period: str | Period) -> dict[str, object]:
        return self.calendar.expected_profile(period)

    def cpi_observations(self) -> tuple[CpiObservation, ...]:
        return load_cpi_observations(self.repo_root, self.cpi_dataset)

    def modulation_dataset(self, period: str | Period) -> ModulationDatasetConfig:
        return self.modulation_registry.select(period)

    def modulation_factors(self, period: str | Period) -> tuple[ModulationFactor, ...]:
        dataset = self.modulation_dataset(period)
        return load_modulation_factors(self.repo_root, dataset)


def load_project_configuration(
    start: Path | None = None,
    *,
    contract_path: Path | None = None,
) -> ProjectConfiguration:
    """Carga la configuración completa desde la raíz del proyecto."""

    repo_root = find_project_root((start or Path.cwd()).resolve())
    resolved_contract_path = (
        contract_path.resolve()
        if contract_path is not None
        else (repo_root / DEFAULT_CONTRACT_PATH).resolve()
    )
    contract = load_contract_config(resolved_contract_path)

    calendar_path = (repo_root / contract.references.calendar_exceptions).resolve()
    cpi_registry_path = (repo_root / contract.references.cpi_registry).resolve()
    modulation_registry_path = (repo_root / contract.references.modulation_registry).resolve()
    tender_path = (repo_root / contract.references.tender_specification).resolve()
    validation_path = (repo_root / contract.references.validation_policy).resolve()

    return ProjectConfiguration(
        repo_root=repo_root,
        contract_path=resolved_contract_path,
        calendar_path=calendar_path,
        cpi_registry_path=cpi_registry_path,
        modulation_registry_path=modulation_registry_path,
        tender_path=tender_path,
        validation_path=validation_path,
        contract=contract,
        calendar=load_operational_calendar_config(calendar_path),
        cpi_dataset=load_cpi_dataset_config(cpi_registry_path),
        modulation_registry=load_modulation_registry(modulation_registry_path),
        tender=load_tender_specification(tender_path),
        validation=load_validation_policy(validation_path),
    )


__all__ = ["DEFAULT_CONTRACT_PATH", "ProjectConfiguration", "load_project_configuration"]
