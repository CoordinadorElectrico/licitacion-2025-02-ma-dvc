"""Identidades contractuales que acompañarán la asignación y valorización DVC."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .contract import ZoneId
from .contractual_dimensions import ContractBlock


class StrictAllocationModel(BaseModel):
    """Base estricta e inmutable para claves de asignación contractual."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )


class ContractIdentity(StrictAllocationModel):
    """Código contractual CNE y suministrador sin perder el valor fuente."""

    codigo_contrato_cne: str = Field(min_length=1)
    suministrador_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    suministrador_nombre_fuente: str = Field(min_length=1)


class ContractAllocationKey(StrictAllocationModel):
    """Clave futura para conservar identidad contractual hasta el DVC final."""

    nombre_corto: str = Field(pattern=r"^[A-Z0-9_]+$")
    concesionaria_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    distribuidora_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    grupo_balance_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    grupo_balance_fuente: str = Field(min_length=1)
    zona: ZoneId
    bloque_id: ContractBlock
    contrato: ContractIdentity

    @field_validator("zona", mode="before")
    @classmethod
    def normalize_zone(cls, value: Any) -> Any:
        return str(value).strip().upper()


class ContractAllocationObservation(StrictAllocationModel):
    """Observación mensual agregada por identidad contractual exacta."""

    periodo: str = Field(pattern=r"^\d{6}$")
    key: ContractAllocationKey
    source_rows_count: int = Field(gt=0)
    energia_kwh: Decimal | None = None


__all__ = [
    "ContractAllocationKey",
    "ContractAllocationObservation",
    "ContractIdentity",
]
