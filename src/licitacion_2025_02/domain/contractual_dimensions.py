"""Dimensiones contractuales explícitas para trazabilidad CNE del DVC."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from enum import StrEnum
from itertools import pairwise
from typing import Any, ClassVar, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .contract import ZoneId
from .period import Period, parse_period


class AssignmentMethod(StrEnum):
    """Método utilizado para atribuir retiros al contrato."""

    DIRECTO = "DIRECTO"
    ASIGNACION_DX = "ASIGNACION_DX"


class ContractBlock(StrEnum):
    """Bloques contractuales vigentes para la Licitación 2025/02."""

    A = "A"
    B = "B"
    C = "C"


class StrictContractualModel(BaseModel):
    """Base estricta e inmutable para dimensiones contractuales."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )


class ContractualDimensionEntry(StrictContractualModel):
    """Identidad explícita de una clave del Balance y su contrato CNE."""

    schema_id: ClassVar[str] = "contractual_dimension_entry@1.0.0"

    nombre_corto: str = Field(pattern=r"^[A-Z0-9_]+$")
    concesionaria_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    concesionaria_nombre: str = Field(min_length=1)
    distribuidora_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    grupo_balance_id: str = Field(pattern=r"^[A-Z0-9_]+$")
    grupo_balance_esperado: str = Field(pattern=r"^[A-Z0-9_]+$")
    zona: ZoneId
    bloque_id: ContractBlock
    metodo_asignacion: AssignmentMethod
    codigo_contrato_directo: str | None = None
    suministrador_directo_id: str | None = Field(default=None, pattern=r"^[A-Z0-9_]+$")
    suministrador_directo_nombre: str | None = None
    vigencia_desde: date
    vigencia_hasta: date

    @classmethod
    def csv_fields(cls) -> tuple[str, ...]:
        """Orden canónico de columnas del maestro CSV."""

        return tuple(cls.model_fields)

    @field_validator(
        "codigo_contrato_directo",
        "suministrador_directo_id",
        "suministrador_directo_nombre",
        mode="before",
    )
    @classmethod
    def blank_to_none(cls, value: Any) -> Any:
        return None if value is None or str(value).strip() == "" else value

    @field_validator("zona", mode="before")
    @classmethod
    def normalize_zone(cls, value: Any) -> Any:
        return str(value).strip().upper()

    @field_validator("bloque_id", "metodo_asignacion", mode="before")
    @classmethod
    def normalize_enum(cls, value: Any) -> Any:
        return str(value).strip().upper()

    @model_validator(mode="after")
    def validate_identity(self) -> Self:
        if self.vigencia_desde > self.vigencia_hasta:
            raise ValueError("vigencia_desde no puede superar vigencia_hasta.")

        direct_values = (
            self.codigo_contrato_directo,
            self.suministrador_directo_id,
            self.suministrador_directo_nombre,
        )
        if self.metodo_asignacion == AssignmentMethod.DIRECTO:
            if any(value is None for value in direct_values):
                raise ValueError(
                    "Una dimensión DIRECTO requiere código y suministrador explícitos."
                )
        elif any(value is not None for value in direct_values):
            raise ValueError(
                "Una dimensión ASIGNACION_DX obtiene código y suministrador desde la fuente mensual."
            )
        return self

    def applies_to(self, period: str | Period | date) -> bool:
        """Indica si la dimensión está vigente para el período mensual."""

        reference = period if isinstance(period, date) else parse_period(period).first_day
        return self.vigencia_desde <= reference <= self.vigencia_hasta


class ContractualDimensionCatalog(StrictContractualModel):
    """Catálogo versionado de identidades contractuales por clave de Balance."""

    schema_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    contract_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_]*$")
    entries: tuple[ContractualDimensionEntry, ...]

    @model_validator(mode="after")
    def validate_catalog(self) -> Self:
        if not self.entries:
            raise ValueError("El catálogo contractual no puede estar vacío.")

        by_owner: defaultdict[str, list[ContractualDimensionEntry]] = defaultdict(list)
        by_group_window: defaultdict[tuple[str, date, date], list[ContractualDimensionEntry]] = (
            defaultdict(list)
        )

        for entry in self.entries:
            by_owner[entry.nombre_corto].append(entry)
            by_group_window[
                (entry.grupo_balance_id, entry.vigencia_desde, entry.vigencia_hasta)
            ].append(entry)

        for owner, rows in by_owner.items():
            ordered = sorted(rows, key=lambda item: (item.vigencia_desde, item.vigencia_hasta))
            for previous, current in pairwise(ordered):
                if current.vigencia_desde <= previous.vigencia_hasta:
                    raise ValueError(f"Vigencias superpuestas para nombre_corto={owner}.")

        expected_blocks = {ContractBlock.A, ContractBlock.B, ContractBlock.C}
        stable_fields = (
            "concesionaria_id",
            "concesionaria_nombre",
            "distribuidora_id",
            "zona",
            "metodo_asignacion",
        )
        for (group_id, _start, _end), rows in by_group_window.items():
            blocks = {row.bloque_id for row in rows}
            if blocks != expected_blocks or len(rows) != 3:
                raise ValueError(
                    f"El grupo {group_id} debe declarar exactamente los bloques A, B y C."
                )
            first = rows[0]
            for row in rows[1:]:
                inconsistent = [
                    field for field in stable_fields if getattr(row, field) != getattr(first, field)
                ]
                if inconsistent:
                    raise ValueError(
                        f"El grupo {group_id} mezcla dimensiones incompatibles: {inconsistent}."
                    )

        identities = [
            (entry.nombre_corto, entry.vigencia_desde, entry.vigencia_hasta)
            for entry in self.entries
        ]
        if len(identities) != len(set(identities)):
            raise ValueError("El catálogo contiene identidades contractuales duplicadas.")
        return self

    def entries_for_period(
        self, period: str | Period | date
    ) -> tuple[ContractualDimensionEntry, ...]:
        """Selecciona una dimensión vigente por nombre corto para el período."""

        selected = tuple(entry for entry in self.entries if entry.applies_to(period))
        owners = [entry.nombre_corto for entry in selected]
        if len(owners) != len(set(owners)):
            raise ValueError(f"Existe más de una dimensión vigente por propietario en {period}.")
        return selected

    def by_owner(self, period: str | Period | date) -> dict[str, ContractualDimensionEntry]:
        """Indexa las dimensiones vigentes por ``nombre_corto``."""

        return {entry.nombre_corto: entry for entry in self.entries_for_period(period)}


__all__ = [
    "AssignmentMethod",
    "ContractBlock",
    "ContractualDimensionCatalog",
    "ContractualDimensionEntry",
]
