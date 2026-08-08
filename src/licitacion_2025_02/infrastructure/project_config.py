"""Carga tipada de la configuración contractual y referencias oficiales."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ValidationError

from ..domain.calendar_config import OperationalCalendarConfig
from ..domain.contract import ContractConfig
from ..domain.errors import ConfigurationFormatError
from ..domain.reference_data import CpiDatasetConfig, ModulationRegistry
from ..domain.tender import TenderSpecification
from ..domain.validation import ValidationPolicy
from .config import load_toml_object


def _load_model[ModelT: BaseModel](path: Path, model_type: type[ModelT]) -> ModelT:
    data = load_toml_object(path)
    try:
        return model_type.model_validate(data)
    except ValidationError as exc:
        raise ConfigurationFormatError(
            f"Configuración inválida en {path.resolve()}:\n{exc}"
        ) from exc


def load_contract_config(path: Path) -> ContractConfig:
    """Carga y valida la configuración contractual canónica."""

    return _load_model(path, ContractConfig)


def load_operational_calendar_config(path: Path) -> OperationalCalendarConfig:
    """Carga y valida las excepciones del calendario operacional."""

    return _load_model(path, OperationalCalendarConfig)


def load_cpi_dataset_config(path: Path) -> CpiDatasetConfig:
    """Carga y valida los metadatos del dataset CPI."""

    return _load_model(path, CpiDatasetConfig)


def load_modulation_registry(path: Path) -> ModulationRegistry:
    """Carga y valida el registro de tablas de modulación por vigencia."""

    return _load_model(path, ModulationRegistry)


def load_validation_policy(path: Path) -> ValidationPolicy:
    """Carga y valida la política formal de controles."""

    return _load_model(path, ValidationPolicy)


def load_tender_specification(path: Path) -> TenderSpecification:
    """Carga y valida la especificación parametrizable de la licitación."""

    return _load_model(path, TenderSpecification)


__all__ = [
    "load_contract_config",
    "load_cpi_dataset_config",
    "load_modulation_registry",
    "load_operational_calendar_config",
    "load_tender_specification",
    "load_validation_policy",
]
