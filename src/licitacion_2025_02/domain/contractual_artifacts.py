"""Artefactos contractuales CNE de la ruta DVC v0.5.0."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Any, ClassVar, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .contract import ZoneId
from .contractual_dimensions import AssignmentMethod, ContractBlock
from .units import decimal_to_text

CONTRACTUAL_SCHEMA_VERSION: Literal["1.0.0"] = "1.0.0"
CONTRACTUAL_TOLERANCE = Decimal("1e-9")


def _serialize(value: Any) -> Any:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return decimal_to_text(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Enum):
        return value.value
    return value


class ContractualArtifact(BaseModel):
    """Base estricta para artefactos CNE versionados."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    schema_version: Literal["1.0.0"] = CONTRACTUAL_SCHEMA_VERSION
    artifact_type: str

    schema_id: ClassVar[str]

    @classmethod
    def csv_fields(cls) -> tuple[str, ...]:
        return tuple(cls.model_fields)

    def to_csv_row(self) -> dict[str, Any]:
        return {key: _serialize(value) for key, value in self.model_dump(mode="python").items()}


class ContractPortionV1(ContractualArtifact):
    """Participación mensual de una identidad CNE dentro de un propietario."""

    artifact_type: Literal["contract_portion"] = "contract_portion"
    periodo: str = Field(pattern=r"^\d{6}$")
    nombre_corto: str = Field(pattern=r"^[A-Z0-9_]+$")
    concesionaria_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    concesionaria_nombre: str = Field(min_length=1)
    distribuidora_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    grupo_balance_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    grupo_balance_fuente: str = Field(min_length=1)
    zona: ZoneId
    bloque_id: ContractBlock
    metodo_asignacion: AssignmentMethod
    codigo_contrato_cne: str = Field(min_length=1)
    suministrador_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    suministrador_nombre_fuente: str = Field(min_length=1)
    energia_codigo_fuente_kwh: Decimal
    energia_licitacion_grupo_kwh: Decimal
    energia_total_grupo_kwh: Decimal
    participacion_dentro_licitacion: Decimal = Field(gt=Decimal("0"), le=Decimal("1"))
    factor_asignacion_agregado: Decimal = Field(ge=Decimal("0"))
    factor_sobre_retiro_original: Decimal = Field(ge=Decimal("0"))
    source_rows_count: int = Field(gt=0)

    schema_id = "contract_portion@1.0.0"

    @field_validator("zona", mode="before")
    @classmethod
    def normalize_zone(cls, value: Any) -> Any:
        return str(value).upper()

    @model_validator(mode="after")
    def validate_factors(self) -> Self:
        expected = self.participacion_dentro_licitacion * self.factor_asignacion_agregado
        if abs(self.factor_sobre_retiro_original - expected) > CONTRACTUAL_TOLERANCE:
            raise ValueError("factor_sobre_retiro_original inconsistente con la participación.")
        return self


class AssignedWithdrawalContractV1(ContractualArtifact):
    """Retiro 15min subdividido por identidad contractual CNE."""

    artifact_type: Literal["assigned_withdrawal_contract_interval"] = (
        "assigned_withdrawal_contract_interval"
    )
    periodo: str = Field(pattern=r"^\d{6}$")
    fecha_operacional: date
    hora_operacional: int = Field(ge=1, le=25)
    cuarto_hora: int = Field(ge=1, le=4)
    hora_mes_operacional: int = Field(ge=1)
    intervalo_operacional: str = Field(pattern=r"^\d{8}_\d{2}_[1-4]$")
    timestamp_referencia: str | None = None
    timestamp_referencia_ambigua: bool = False
    zona: ZoneId
    nombre_barra_retiro: str = Field(min_length=1)
    tension_retiro_kv: int = Field(gt=0)
    clave: str = Field(min_length=1)
    nombre_corto: str = Field(pattern=r"^[A-Z0-9_]+$")
    descripcion: str | None = None
    metodo_asignacion: AssignmentMethod
    factor_asignacion_agregado: Decimal = Field(ge=Decimal("0"))
    participacion_contractual: Decimal = Field(gt=Decimal("0"), le=Decimal("1"))
    factor_contractual_sobre_retiro: Decimal = Field(ge=Decimal("0"))
    energia_retiro_original_kwh: Decimal
    energia_asignada_agregada_kwh: Decimal
    energia_asignada_contractual_kwh: Decimal
    concesionaria_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    concesionaria_nombre: str = Field(min_length=1)
    distribuidora_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    grupo_balance_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    grupo_balance_fuente: str = Field(min_length=1)
    bloque_id: ContractBlock
    codigo_contrato_cne: str = Field(min_length=1)
    suministrador_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    suministrador_nombre_fuente: str = Field(min_length=1)

    schema_id = "assigned_withdrawal_contract_interval@1.0.0"

    @field_validator("zona", mode="before")
    @classmethod
    def normalize_zone(cls, value: Any) -> Any:
        return str(value).upper()


class PurchasePointContractEnergyV1(ContractualArtifact):
    """Energía en punto de compra preservando identidad CNE."""

    artifact_type: Literal["purchase_point_contract_energy_interval"] = (
        "purchase_point_contract_energy_interval"
    )
    periodo: str = Field(pattern=r"^\d{6}$")
    fecha_operacional: date
    hora_operacional: int = Field(ge=1, le=25)
    cuarto_hora: int = Field(ge=1, le=4)
    hora_mes_operacional: int = Field(ge=1)
    intervalo_operacional: str = Field(pattern=r"^\d{8}_\d{2}_[1-4]$")
    timestamp_referencia: str | None = None
    timestamp_referencia_ambigua: bool = False
    zona: ZoneId
    barra_punto_compra: str = Field(min_length=1)
    nombre_corto: str = Field(pattern=r"^[A-Z0-9_]+$")
    concesionaria_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    concesionaria_nombre: str = Field(min_length=1)
    distribuidora_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    grupo_balance_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    grupo_balance_fuente: str = Field(min_length=1)
    bloque_id: ContractBlock
    metodo_asignacion: AssignmentMethod
    codigo_contrato_cne: str = Field(min_length=1)
    suministrador_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    suministrador_nombre_fuente: str = Field(min_length=1)
    participacion_contractual: Decimal = Field(gt=Decimal("0"), le=Decimal("1"))
    energia_punto_compra_kwh: Decimal
    source_rows_count: int = Field(gt=0)

    schema_id = "purchase_point_contract_energy_interval@1.0.0"

    @field_validator("zona", mode="before")
    @classmethod
    def normalize_zone(cls, value: Any) -> Any:
        return str(value).upper()


class DVCContractIntervalV1(ContractualArtifact):
    """DVC quinceminutal desagregado por contrato CNE y suministrador."""

    artifact_type: Literal["dvc_contract_interval"] = "dvc_contract_interval"
    periodo: str = Field(pattern=r"^\d{6}$")
    fecha_operacional: date
    hora_operacional: int = Field(ge=1, le=25)
    cuarto_hora: int = Field(ge=1, le=4)
    hora_mes_operacional: int = Field(ge=1)
    intervalo_operacional: str = Field(pattern=r"^\d{8}_\d{2}_[1-4]$")
    timestamp_referencia: str | None = None
    timestamp_referencia_ambigua: bool = False
    zona: ZoneId
    barra_punto_compra: str = Field(min_length=1)
    nombre_corto: str = Field(pattern=r"^[A-Z0-9_]+$")
    concesionaria_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    concesionaria_nombre: str = Field(min_length=1)
    distribuidora_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    grupo_balance_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    grupo_balance_fuente: str = Field(min_length=1)
    bloque_id: ContractBlock
    metodo_asignacion: AssignmentMethod
    codigo_contrato_cne: str = Field(min_length=1)
    suministrador_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    suministrador_nombre_fuente: str = Field(min_length=1)
    energia_punto_compra_kwh: Decimal
    fm_punto_compra: Decimal = Field(gt=Decimal("0"))
    fm_punto_oferta: Decimal = Field(gt=Decimal("0"))
    factor_modulacion: Decimal = Field(gt=Decimal("0"))
    energia_equivalente_mwh: Decimal
    mai_usd_mwh: Decimal
    dvc_usd: Decimal
    source_rows_count: int = Field(gt=0)
    metodologia_calculo: str = Field(min_length=1)

    schema_id = "dvc_contract_interval@1.0.0"

    @field_validator("zona", mode="before")
    @classmethod
    def normalize_zone(cls, value: Any) -> Any:
        return str(value).upper()


__all__ = [
    "AssignedWithdrawalContractV1",
    "ContractPortionV1",
    "DVCContractIntervalV1",
    "PurchasePointContractEnergyV1",
]
