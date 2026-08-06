"""Contratos canónicos versionados para artefactos MA y DVC."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import Enum, StrEnum
from typing import Any, ClassVar, Final, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .calendar import build_intervalo_operacional, build_timestamp_reference
from .contract import ZoneId
from .errors import DataContractError
from .models import MaBand
from .period import parse_period
from .units import decimal_to_text

SCHEMA_VERSION_V2: Final[Literal["2.0.0"]] = "2.0.0"
DECIMAL_TOLERANCE = Decimal("1e-9")
ENERGY_TOLERANCE = Decimal("1e-6")


class ArtifactType(StrEnum):
    """Identificadores estables de los artefactos tabulares productivos."""

    MA_INTERVAL = "ma_interval"
    ASSIGNED_WITHDRAWAL_INTERVAL = "assigned_withdrawal_interval"
    PURCHASE_POINT_ENERGY_INTERVAL = "purchase_point_energy_interval"
    DVC_INTERVAL = "dvc_interval"
    DVC_HOUR = "dvc_hour"


def _parse_csv_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in {"1", "true", "si", "sí", "yes"}:
        return True
    if normalized in {"0", "false", "no", ""}:
        return False
    raise ValueError(f"Valor booleano inválido: {value!r}.")


def _serialize_csv_value(value: Any) -> Any:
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


class ArtifactModel(BaseModel):
    """Base estricta para filas de artefactos CSV versionados."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )

    schema_version: Literal["2.0.0"] = SCHEMA_VERSION_V2
    artifact_type: str

    artifact_type_value: ClassVar[ArtifactType]
    schema_id: ClassVar[str]

    @classmethod
    def csv_fields(cls) -> tuple[str, ...]:
        """Devuelve el orden canónico de columnas del artefacto."""

        return tuple(cls.model_fields)

    def to_csv_row(self) -> dict[str, Any]:
        """Serializa una fila respetando tipos y precisión decimal."""

        payload = self.model_dump(mode="python")
        return {key: _serialize_csv_value(value) for key, value in payload.items()}

    @classmethod
    def from_csv_row(cls, row: dict[str, Any]) -> Self:
        """Valida y convierte una fila leída desde CSV."""

        try:
            return cls.model_validate(row)
        except (TypeError, ValueError) as exc:
            raise DataContractError(f"Fila inválida para {cls.schema_id}: {exc}") from exc


class OperationalIntervalArtifact(ArtifactModel):
    """Campos temporales comunes a artefactos quinceminutales."""

    periodo: str = Field(pattern=r"^\d{6}$")
    fecha_operacional: date
    hora_operacional: int = Field(ge=1, le=25)
    cuarto_hora: int = Field(ge=1, le=4)
    hora_mes_operacional: int = Field(ge=1)
    intervalo_operacional: str = Field(pattern=r"^\d{8}_\d{2}_[1-4]$")
    timestamp_referencia: str | None = None
    timestamp_referencia_ambigua: bool = False

    @field_validator("timestamp_referencia", mode="before")
    @classmethod
    def blank_timestamp_to_none(cls, value: Any) -> Any:
        return None if value is None or str(value).strip() == "" else value

    @field_validator("timestamp_referencia_ambigua", mode="before")
    @classmethod
    def parse_ambiguous_flag(cls, value: Any) -> bool:
        return _parse_csv_bool(value)

    @model_validator(mode="after")
    def validate_operational_identity(self) -> Self:
        parsed_period = parse_period(self.periodo)
        if (
            self.fecha_operacional.year != parsed_period.year
            or self.fecha_operacional.month != parsed_period.month
        ):
            raise ValueError(
                "fecha_operacional no pertenece al periodo declarado: "
                f"periodo={self.periodo}, fecha={self.fecha_operacional}."
            )

        expected_key = build_intervalo_operacional(
            self.fecha_operacional,
            self.hora_operacional,
            self.cuarto_hora,
        )
        if self.intervalo_operacional != expected_key:
            raise ValueError(
                "intervalo_operacional inconsistente: "
                f"observado={self.intervalo_operacional!r}, esperado={expected_key!r}."
            )

        expected_timestamp, expected_ambiguous = build_timestamp_reference(
            self.fecha_operacional,
            self.hora_operacional,
            self.cuarto_hora,
        )
        if self.timestamp_referencia_ambigua != expected_ambiguous:
            raise ValueError(
                "timestamp_referencia_ambigua no coincide con la identidad operacional."
            )
        if (
            self.timestamp_referencia is not None
            and self.timestamp_referencia != expected_timestamp
        ):
            raise ValueError(
                "timestamp_referencia no coincide con la identidad operacional: "
                f"observado={self.timestamp_referencia!r}, esperado={expected_timestamp!r}."
            )
        return self


class MAIntervalV2(OperationalIntervalArtifact):
    """Resultado canónico del MA para un intervalo y una zona."""

    artifact_type: Literal["ma_interval"] = ArtifactType.MA_INTERVAL.value
    zona: ZoneId
    barra_oferta: str = Field(min_length=1)
    tension_oferta_kv: int = Field(gt=0)
    cmg_usd_mwh: Decimal
    precio_energia_indexado_usd_mwh: Decimal
    pci_usd_mwh: Decimal
    pmme_usd_mwh: Decimal = Field(gt=Decimal("0"))
    limite_inferior_usd_mwh: Decimal
    limite_activacion_inferior_usd_mwh: Decimal
    limite_activacion_superior_usd_mwh: Decimal
    limite_superior_usd_mwh: Decimal
    banda_ma: MaBand
    mai_usd_mwh: Decimal
    fuente_cmg: str = Field(min_length=1)
    metodologia_calculo: str = Field(min_length=1)
    motor_calculo: str = Field(min_length=1)

    artifact_type_value = ArtifactType.MA_INTERVAL
    schema_id = "ma_interval@2.0.0"

    @field_validator("zona", mode="before")
    @classmethod
    def normalize_zone(cls, value: Any) -> Any:
        return str(value).upper()

    @model_validator(mode="after")
    def validate_ma_identity(self) -> Self:
        expected_mai = self.pci_usd_mwh - self.precio_energia_indexado_usd_mwh
        if abs(self.mai_usd_mwh - expected_mai) > DECIMAL_TOLERANCE:
            raise ValueError(
                "MAi debe ser igual a PCi - PrecioEnergía: "
                f"observado={self.mai_usd_mwh}, esperado={expected_mai}."
            )
        thresholds = (
            self.limite_inferior_usd_mwh,
            self.limite_activacion_inferior_usd_mwh,
            self.limite_activacion_superior_usd_mwh,
            self.limite_superior_usd_mwh,
        )
        if thresholds != tuple(sorted(thresholds)) or len(set(thresholds)) != 4:
            raise ValueError("Los cuatro umbrales MA deben ser estrictamente crecientes.")
        return self


class RetiroAsignadoIntervalV2(OperationalIntervalArtifact):
    """Retiro atribuible a la Licitación 2025/02 en un intervalo."""

    artifact_type: Literal["assigned_withdrawal_interval"] = (
        ArtifactType.ASSIGNED_WITHDRAWAL_INTERVAL.value
    )
    zona: ZoneId
    nombre_barra_retiro: str = Field(min_length=1)
    tension_retiro_kv: int = Field(gt=0)
    clave: str = Field(min_length=1)
    nombre_corto: str = Field(min_length=1)
    descripcion: str | None = None
    metodo_asignacion: str = Field(min_length=1)
    factor_asignacion: Decimal = Field(ge=Decimal("0"))
    energia_retiro_original_kwh: Decimal
    energia_asignada_kwh: Decimal
    fecha_medicion_origen: str | None = None
    cuarto_hora_mes_origen: int | None = Field(default=None, ge=1)
    zona_balance_origen: str | None = None

    artifact_type_value = ArtifactType.ASSIGNED_WITHDRAWAL_INTERVAL
    schema_id = "assigned_withdrawal_interval@2.0.0"

    @field_validator("zona", mode="before")
    @classmethod
    def normalize_zone(cls, value: Any) -> Any:
        return str(value).upper()

    @field_validator(
        "descripcion",
        "fecha_medicion_origen",
        "zona_balance_origen",
        mode="before",
    )
    @classmethod
    def blanks_to_none(cls, value: Any) -> Any:
        return None if value is None or str(value).strip() == "" else value

    @field_validator("cuarto_hora_mes_origen", mode="before")
    @classmethod
    def parse_optional_source_quarter(cls, value: Any) -> Any:
        if value is None or str(value).strip() == "":
            return None
        return value

    @model_validator(mode="after")
    def validate_assignment_identity(self) -> Self:
        expected = self.energia_retiro_original_kwh * self.factor_asignacion
        if abs(self.energia_asignada_kwh - expected) > ENERGY_TOLERANCE:
            raise ValueError(
                "energia_asignada_kwh no coincide con energía original multiplicada por el factor: "
                f"observado={self.energia_asignada_kwh}, esperado={expected}."
            )
        return self


class EnergiaPuntoCompraIntervalV2(OperationalIntervalArtifact):
    """Energía referenciada y expandida en un punto de compra."""

    artifact_type: Literal["purchase_point_energy_interval"] = (
        ArtifactType.PURCHASE_POINT_ENERGY_INTERVAL.value
    )
    zona: ZoneId
    barra_punto_compra: str = Field(min_length=1)
    energia_punto_compra_kwh: Decimal
    source_rows_count: int = Field(ge=0)

    artifact_type_value = ArtifactType.PURCHASE_POINT_ENERGY_INTERVAL
    schema_id = "purchase_point_energy_interval@2.0.0"

    @field_validator("zona", mode="before")
    @classmethod
    def normalize_zone(cls, value: Any) -> Any:
        return str(value).upper()


class DVCIntervalV2(OperationalIntervalArtifact):
    """Valorización DVC de un punto de compra en un intervalo."""

    artifact_type: Literal["dvc_interval"] = ArtifactType.DVC_INTERVAL.value
    zona: ZoneId
    barra_punto_compra: str = Field(min_length=1)
    energia_punto_compra_kwh: Decimal
    fm_punto_compra: Decimal = Field(gt=Decimal("0"))
    fm_punto_oferta: Decimal = Field(gt=Decimal("0"))
    factor_modulacion: Decimal = Field(gt=Decimal("0"))
    energia_equivalente_mwh: Decimal
    mai_usd_mwh: Decimal
    dvc_usd: Decimal
    source_rows_count: int = Field(ge=0)
    metodologia_calculo: str = Field(min_length=1)

    artifact_type_value = ArtifactType.DVC_INTERVAL
    schema_id = "dvc_interval@2.0.0"

    @field_validator("zona", mode="before")
    @classmethod
    def normalize_zone(cls, value: Any) -> Any:
        return str(value).upper()

    @model_validator(mode="after")
    def validate_dvc_identity(self) -> Self:
        expected_factor = self.fm_punto_compra / self.fm_punto_oferta
        if abs(self.factor_modulacion - expected_factor) > DECIMAL_TOLERANCE:
            raise ValueError("factor_modulacion no coincide con fm_punto_compra/fm_punto_oferta.")
        expected_energy = self.energia_punto_compra_kwh * self.factor_modulacion / Decimal("-1000")
        if abs(self.energia_equivalente_mwh - expected_energy) > ENERGY_TOLERANCE:
            raise ValueError("energia_equivalente_mwh no coincide con la convención contractual.")
        expected_dvc = self.energia_equivalente_mwh * self.mai_usd_mwh
        if abs(self.dvc_usd - expected_dvc) > ENERGY_TOLERANCE:
            raise ValueError("dvc_usd no coincide con energía equivalente multiplicada por MAi.")
        return self


class DVCHourV2(ArtifactModel):
    """Consolidación horaria posterior a la valorización quinceminutal."""

    artifact_type: Literal["dvc_hour"] = ArtifactType.DVC_HOUR.value
    periodo: str = Field(pattern=r"^\d{6}$")
    fecha_operacional: date
    hora_operacional: int = Field(ge=1, le=25)
    hora_mes_operacional: int = Field(ge=1)
    timestamp_referencia_hora: str | None = None
    timestamp_referencia_ambigua: bool = False
    intervalos_z2: int = Field(ge=0)
    intervalos_z3: int = Field(ge=0)
    energia_equivalente_z2_mwh: Decimal
    energia_equivalente_z3_mwh: Decimal
    energia_equivalente_total_mwh: Decimal
    dvc_z2_usd: Decimal
    dvc_z3_usd: Decimal
    dvc_total_usd: Decimal
    mai_equivalente_z2_usd_mwh: Decimal | None = None
    mai_equivalente_z3_usd_mwh: Decimal | None = None
    metodologia_calculo: str = Field(min_length=1)

    artifact_type_value = ArtifactType.DVC_HOUR
    schema_id = "dvc_hour@2.0.0"

    @field_validator("timestamp_referencia_hora", mode="before")
    @classmethod
    def blank_timestamp_to_none(cls, value: Any) -> Any:
        return None if value is None or str(value).strip() == "" else value

    @field_validator("timestamp_referencia_ambigua", mode="before")
    @classmethod
    def parse_ambiguous_flag(cls, value: Any) -> bool:
        return _parse_csv_bool(value)

    @field_validator(
        "mai_equivalente_z2_usd_mwh",
        "mai_equivalente_z3_usd_mwh",
        mode="before",
    )
    @classmethod
    def blank_decimal_to_none(cls, value: Any) -> Any:
        return None if value is None or str(value).strip() == "" else value

    @model_validator(mode="after")
    def validate_hourly_totals(self) -> Self:
        parsed_period = parse_period(self.periodo)
        if (
            self.fecha_operacional.year != parsed_period.year
            or self.fecha_operacional.month != parsed_period.month
        ):
            raise ValueError("fecha_operacional no pertenece al periodo declarado.")

        expected_energy = self.energia_equivalente_z2_mwh + self.energia_equivalente_z3_mwh
        if abs(self.energia_equivalente_total_mwh - expected_energy) > ENERGY_TOLERANCE:
            raise ValueError("La energía equivalente total no coincide con Z2 + Z3.")

        expected_dvc = self.dvc_z2_usd + self.dvc_z3_usd
        if abs(self.dvc_total_usd - expected_dvc) > ENERGY_TOLERANCE:
            raise ValueError("El DVC total no coincide con Z2 + Z3.")

        for zone, energy, dvc, maeq in (
            (
                "Z2",
                self.energia_equivalente_z2_mwh,
                self.dvc_z2_usd,
                self.mai_equivalente_z2_usd_mwh,
            ),
            (
                "Z3",
                self.energia_equivalente_z3_mwh,
                self.dvc_z3_usd,
                self.mai_equivalente_z3_usd_mwh,
            ),
        ):
            if energy == 0:
                if maeq is not None:
                    raise ValueError(
                        f"MA equivalente {zone} debe ser nulo cuando la energía es cero."
                    )
            else:
                expected_maeq = dvc / energy
                if maeq is None or abs(maeq - expected_maeq) > DECIMAL_TOLERANCE:
                    raise ValueError(f"MA equivalente {zone} no coincide con DVC/energía.")
        return self


ARTIFACT_MODELS: tuple[type[ArtifactModel], ...] = (
    MAIntervalV2,
    RetiroAsignadoIntervalV2,
    EnergiaPuntoCompraIntervalV2,
    DVCIntervalV2,
    DVCHourV2,
)

ARTIFACT_MODEL_BY_TYPE: dict[ArtifactType, type[ArtifactModel]] = {
    model.artifact_type_value: model for model in ARTIFACT_MODELS
}

__all__ = [
    "ARTIFACT_MODELS",
    "ARTIFACT_MODEL_BY_TYPE",
    "SCHEMA_VERSION_V2",
    "ArtifactModel",
    "ArtifactType",
    "DVCHourV2",
    "DVCIntervalV2",
    "EnergiaPuntoCompraIntervalV2",
    "MAIntervalV2",
    "RetiroAsignadoIntervalV2",
]
