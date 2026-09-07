"""Modelos tipados de la configuración contractual de la Licitación 2025/02."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from enum import StrEnum
from itertools import pairwise

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .errors import ConfigurationFormatError
from .rounding import ParameterRoundingPolicy


class ZoneId(StrEnum):
    """Zonas contractuales implementadas por la Licitación 2025/02."""

    Z2 = "Z2"
    Z3 = "Z3"


class ContractStatus(StrEnum):
    """Estado administrativo de la configuración contractual."""

    DRAFT = "draft"
    PRODUCTIVE = "productive"
    RETIRED = "retired"


class StrictModel(BaseModel):
    """Base inmutable y estricta para configuraciones controladas."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )


class NormativeSource(StrictModel):
    """Referencia documental que respalda una regla o parámetro."""

    source_id: str = Field(min_length=1)
    document_type: str = Field(min_length=1)
    title: str = Field(min_length=1)
    reference: str = Field(min_length=1)
    published_on: date | None = None
    notes: str | None = None


class OfferPointConfig(StrictModel):
    """Punto de oferta y alias operativos utilizados por una zona."""

    zone: ZoneId
    source_bar_name: str = Field(min_length=1)
    official_bar_name: str = Field(min_length=1)
    modulation_bar_name: str = Field(min_length=1)
    tension_kv: int = Field(gt=0)
    aliases: tuple[str, ...] = ()

    @field_validator("aliases")
    @classmethod
    def validate_aliases(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        normalized = tuple(alias.strip() for alias in value if alias.strip())
        if len(set(alias.upper() for alias in normalized)) != len(normalized):
            raise ValueError("Los alias del punto de oferta no pueden repetirse.")
        return normalized


class IndexationConfig(StrictModel):
    """Parámetros de indexación de la oferta adjudicada."""

    coefficient_a1: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    coefficient_a2: Decimal = Field(ge=Decimal("0"), le=Decimal("1"))
    index_1_id: str = Field(min_length=1)
    index_2_id: str = Field(min_length=1)
    lag_months: int = Field(ge=0)
    window_months: int = Field(gt=0)
    base_window_start: date
    base_window_end: date
    require_complete_window: bool = True

    @model_validator(mode="after")
    def validate_indexation(self) -> IndexationConfig:
        if self.coefficient_a1 + self.coefficient_a2 != Decimal("1"):
            raise ValueError("Los coeficientes a1 y a2 deben sumar exactamente 1.")

        months = (
            (self.base_window_end.year - self.base_window_start.year) * 12
            + self.base_window_end.month
            - self.base_window_start.month
            + 1
        )
        if self.base_window_start.day != 1 or self.base_window_end.day != 1:
            raise ValueError("La ventana base debe expresarse con el primer día de cada mes.")
        if months != self.window_months:
            raise ValueError(
                "La ventana base no contiene la cantidad de meses declarada: "
                f"observados={months}, esperados={self.window_months}."
            )
        return self


class MaBandMultipliers(StrictModel):
    """Multiplicadores que definen las cinco reglas del mecanismo MA."""

    lower_cap: Decimal = Field(ge=Decimal("0"))
    lower_trigger: Decimal = Field(gt=Decimal("0"))
    upper_trigger: Decimal = Field(gt=Decimal("0"))
    upper_cap: Decimal = Field(gt=Decimal("0"))

    @model_validator(mode="after")
    def validate_order(self) -> MaBandMultipliers:
        values = (
            self.lower_cap,
            self.lower_trigger,
            self.upper_trigger,
            self.upper_cap,
        )
        if values != tuple(sorted(values)) or len(set(values)) != 4:
            raise ValueError(
                "Los multiplicadores MA deben ser estrictamente crecientes: "
                "lower_cap < lower_trigger < upper_trigger < upper_cap."
            )
        return self


class MaConfig(StrictModel):
    """Parámetros contractuales del Mecanismo de Ajuste de Precios."""

    pmme_usd_mwh: Decimal = Field(gt=Decimal("0"))
    calculation_granularity: str = Field(min_length=1)
    multipliers: MaBandMultipliers


class MaThresholds(StrictModel):
    """Umbrales derivados exclusivamente desde PMMe y sus multiplicadores."""

    lower_cap_usd_mwh: Decimal
    lower_trigger_usd_mwh: Decimal
    upper_trigger_usd_mwh: Decimal
    upper_cap_usd_mwh: Decimal
    reference_usd_mwh: Decimal | None = None

    def as_labelled_mapping(self) -> dict[str, Decimal]:
        """Entrega los umbrales en el orden utilizado por reportes y manifests."""

        return {
            "0.3x": self.lower_cap_usd_mwh,
            "0.5x": self.lower_trigger_usd_mwh,
            "1.0x": (
                self.reference_usd_mwh
                if self.reference_usd_mwh is not None
                else self.lower_trigger_usd_mwh / Decimal("0.5")
            ),
            "1.5x": self.upper_trigger_usd_mwh,
            "1.7x": self.upper_cap_usd_mwh,
        }


class DvcConfig(StrictModel):
    """Convenciones contractuales necesarias para construir energía y DVC."""

    kwh_per_mwh: Decimal = Field(gt=Decimal("0"))
    withdrawal_sign_multiplier: Decimal
    reference_sum_tolerance: Decimal = Field(ge=Decimal("0"))
    factor_tolerance: Decimal = Field(ge=Decimal("0"))
    zero_energy_tolerance_mwh: Decimal = Field(ge=Decimal("0"))

    @model_validator(mode="after")
    def validate_sign(self) -> DvcConfig:
        if self.withdrawal_sign_multiplier not in {Decimal("-1"), Decimal("1")}:
            raise ValueError("withdrawal_sign_multiplier debe ser exactamente -1 o 1.")
        return self


class ReferencePaths(StrictModel):
    """Rutas versionadas de datos de referencia y excepciones."""

    calendar_exceptions: str = Field(min_length=1)
    cpi_registry: str = Field(min_length=1)
    modulation_registry: str = Field(min_length=1)
    tender_specification: str = Field(min_length=1)
    validation_policy: str = Field(min_length=1)


class WorkflowConfig(StrictModel):
    """Rutas de configuración que componen el flujo mensual del contrato."""

    calculation_methodology: str = Field(min_length=1)
    cmg_extract: str = Field(min_length=1)
    dvc_extract_withdrawals: str = Field(min_length=1)
    dvc_transform_withdrawals: str = Field(min_length=1)
    dvc_purchase_point: str = Field(min_length=1)
    dvc_report: str = Field(min_length=1)

    def as_mapping(self) -> dict[str, str]:
        """Entrega las rutas con identificadores estables para el orquestador."""

        return {
            "calculation_methodology": self.calculation_methodology,
            "cmg_extract": self.cmg_extract,
            "dvc_extract_withdrawals": self.dvc_extract_withdrawals,
            "dvc_transform_withdrawals": self.dvc_transform_withdrawals,
            "dvc_purchase_point": self.dvc_purchase_point,
            "dvc_report": self.dvc_report,
        }


class ContractConfig(StrictModel):
    """Configuración contractual canónica de la Licitación 2025/02."""

    schema_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    contract_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    status: ContractStatus
    supplier_id: str = Field(min_length=1)
    supplier_name: str = Field(min_length=1)
    proposal_date: date
    supply_start: date
    supply_end: date
    price_base_usd_mwh: Decimal = Field(gt=Decimal("0"))
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    indexation: IndexationConfig
    ma: MaConfig
    dvc: DvcConfig
    offer_points: tuple[OfferPointConfig, ...]
    references: ReferencePaths
    workflow: WorkflowConfig
    normative_sources: tuple[NormativeSource, ...] = ()
    rounding: ParameterRoundingPolicy = Field(default_factory=ParameterRoundingPolicy)

    @model_validator(mode="after")
    def validate_contract(self) -> ContractConfig:
        if self.supply_start > self.supply_end:
            raise ValueError("La fecha de inicio del suministro no puede superar su término.")
        zones = [point.zone for point in self.offer_points]
        if len(zones) != len(set(zones)):
            raise ValueError("Cada zona contractual debe tener un único punto de oferta.")
        if set(zones) != {ZoneId.Z2, ZoneId.Z3}:
            raise ValueError("La configuración debe contener exactamente los puntos Z2 y Z3.")
        return self

    @property
    def thresholds(self) -> MaThresholds:
        """Deriva todos los umbrales sin constantes duplicadas."""

        pmme = self.ma.pmme_usd_mwh
        multipliers = self.ma.multipliers
        apply = self.rounding.apply
        thresholds = MaThresholds(
            lower_cap_usd_mwh=apply(pmme * multipliers.lower_cap),
            lower_trigger_usd_mwh=apply(pmme * multipliers.lower_trigger),
            upper_trigger_usd_mwh=apply(pmme * multipliers.upper_trigger),
            upper_cap_usd_mwh=apply(pmme * multipliers.upper_cap),
            reference_usd_mwh=apply(pmme * Decimal("1")),
        )
        values = (
            thresholds.lower_cap_usd_mwh,
            thresholds.lower_trigger_usd_mwh,
            thresholds.upper_trigger_usd_mwh,
            thresholds.upper_cap_usd_mwh,
        )
        if any(left >= right for left, right in pairwise(values)):
            raise ConfigurationFormatError("Los umbrales MA efectivos deben ser crecientes.")
        return thresholds

    def offer_point(self, zone: ZoneId | str) -> OfferPointConfig:
        """Obtiene el punto de oferta configurado para una zona."""

        try:
            parsed_zone = ZoneId(str(zone).upper())
        except ValueError as exc:
            raise ConfigurationFormatError(f"Zona contractual no soportada: {zone!r}.") from exc

        for point in self.offer_points:
            if point.zone == parsed_zone:
                return point
        raise ConfigurationFormatError(f"No existe punto de oferta para {parsed_zone.value}.")

    def offer_point_targets(self) -> tuple[dict[str, str | int], ...]:
        """Adapta los puntos de oferta al formato histórico de extracción CMg."""

        return tuple(
            {
                "barra": point.source_bar_name,
                "tension": point.tension_kv,
                "zona": point.zone.value.lower(),
                "role": "barra_oferta",
            }
            for point in self.offer_points
        )


__all__ = [
    "ContractConfig",
    "ContractStatus",
    "DvcConfig",
    "IndexationConfig",
    "MaBandMultipliers",
    "MaConfig",
    "MaThresholds",
    "NormativeSource",
    "OfferPointConfig",
    "ReferencePaths",
    "WorkflowConfig",
    "ZoneId",
]
