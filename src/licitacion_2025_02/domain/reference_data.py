"""Modelos tipados de índices y factores oficiales con vigencia."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from itertools import pairwise

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .errors import ValiditySelectionError
from .period import Period, parse_period


class StrictModel(BaseModel):
    """Base inmutable y estricta para referencias oficiales."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )


class ReferenceComponent(StrEnum):
    """Componente regulatoria representada por un dataset."""

    CPI = "cpi"
    MODULATION_ENERGY = "modulation_energy"


class CpiObservation(StrictModel):
    """Observación mensual trazable del CPI aplicable."""

    month: date
    value: Decimal = Field(gt=Decimal("0"))
    source: str = Field(min_length=1)
    source_document: str = Field(min_length=1)
    downloaded_on: date
    is_substitution: bool = False
    notes: str | None = None

    @field_validator("month")
    @classmethod
    def validate_month(cls, value: date) -> date:
        if value.day != 1:
            raise ValueError("El mes CPI debe representarse mediante su primer día.")
        return value


class CpiDatasetConfig(StrictModel):
    """Metadatos e integridad del dataset CPI."""

    schema_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    dataset_id: str = Field(min_length=1)
    component: ReferenceComponent
    series_id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    path: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_authority: str = Field(min_length=1)
    unit: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_component(self) -> CpiDatasetConfig:
        if self.component != ReferenceComponent.CPI:
            raise ValueError("El registro CPI debe declarar component='cpi'.")
        return self


class ModulationFactor(StrictModel):
    """Factor de modulación de energía por barra."""

    bar_name: str = Field(min_length=1)
    tension_kv: int = Field(gt=0)
    factor_energy: Decimal = Field(gt=Decimal("0"))

    @property
    def canonical_key(self) -> tuple[str, int]:
        return self.bar_name.upper(), self.tension_kv


class ModulationDatasetConfig(StrictModel):
    """Dataset de modulación aplicable durante un intervalo de vigencia."""

    dataset_id: str = Field(min_length=1)
    component: ReferenceComponent
    effective_from: date
    effective_to: date | None = None
    published_on: date
    source_document: str = Field(min_length=1)
    path: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_record_count: int = Field(gt=0)
    notes: str | None = None

    @model_validator(mode="after")
    def validate_dataset(self) -> ModulationDatasetConfig:
        if self.component != ReferenceComponent.MODULATION_ENERGY:
            raise ValueError("El dataset debe declarar component='modulation_energy'.")
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("La fecha final de vigencia no puede anteceder al inicio.")
        return self

    def applies_to(self, value: date) -> bool:
        return self.effective_from <= value and (
            self.effective_to is None or value <= self.effective_to
        )


class ModulationRegistry(StrictModel):
    """Registro no solapado de tablas de modulación de energía."""

    schema_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    registry_id: str = Field(min_length=1)
    description: str = Field(min_length=1)
    datasets: tuple[ModulationDatasetConfig, ...]

    @model_validator(mode="after")
    def validate_registry(self) -> ModulationRegistry:
        if not self.datasets:
            raise ValueError("El registro de modulación debe contener al menos un dataset.")
        ids = [item.dataset_id for item in self.datasets]
        if len(ids) != len(set(ids)):
            raise ValueError("Los identificadores de datasets de modulación deben ser únicos.")

        ordered = sorted(self.datasets, key=lambda item: item.effective_from)
        for previous, current in pairwise(ordered):
            if previous.effective_to is None or previous.effective_to >= current.effective_from:
                raise ValueError(
                    "Las vigencias de modulación se superponen: "
                    f"{previous.dataset_id!r} y {current.dataset_id!r}."
                )
        return self

    def select(self, period: str | Period) -> ModulationDatasetConfig:
        """Selecciona una única tabla según el primer día del período mensual."""

        target_date = parse_period(period).first_day
        matches = [item for item in self.datasets if item.applies_to(target_date)]
        if len(matches) != 1:
            raise ValiditySelectionError(
                "No existe una única tabla de modulación aplicable a "
                f"{target_date.isoformat()}: coincidencias={len(matches)}."
            )
        return matches[0]


__all__ = [
    "CpiDatasetConfig",
    "CpiObservation",
    "ModulationDatasetConfig",
    "ModulationFactor",
    "ModulationRegistry",
    "ReferenceComponent",
]
