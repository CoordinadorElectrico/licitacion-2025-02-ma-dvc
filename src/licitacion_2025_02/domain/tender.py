"""Especificación parametrizable de licitaciones y contratos de suministro."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictTenderModel(BaseModel):
    """Base estricta e inmutable para la entidad licitación."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )


class TenderStatus(StrEnum):
    """Estado administrativo de una especificación de licitación."""

    DRAFT = "draft"
    PRODUCTIVE = "productive"
    RETIRED = "retired"


class TenderProcessType(StrEnum):
    """Familias de procesos soportadas por el motor parametrizable."""

    REGULAR = "regular"
    EXCEPTIONAL_SHORT_TERM_135_QUINQUIES = "exceptional_short_term_135_quinquies"


class ElectricalPointRole(StrEnum):
    """Roles que puede cumplir un punto eléctrico dentro del proceso."""

    OFFER = "offer"
    PURCHASE = "purchase"
    WITHDRAWAL = "withdrawal"


class ProrationMethod(StrEnum):
    """Métodos declarativos de asignación o prorrata contractual."""

    DIRECT = "direct"
    MCYF = "mcyf"
    CONTRACT_TABLE = "contract_table"
    NOT_APPLICABLE = "not_applicable"


class QuantityType(StrEnum):
    """Tipos de cantidades licitadas o adjudicadas."""

    BASE = "base"
    VARIABLE = "variable"
    COMBINED = "combined"
    NOT_DECLARED = "not_declared"


class TenderCapabilities(StrictTenderModel):
    """Capacidades activadas por las Bases del proceso."""

    ma_enabled: bool
    dvc_enabled: bool
    power_enabled: bool
    base_variable_quantities: bool
    block_subblocks: bool
    offer_grouping: bool

    @model_validator(mode="after")
    def validate_ma_dvc_pair(self) -> TenderCapabilities:
        if self.dvc_enabled and not self.ma_enabled:
            raise ValueError("DVC no puede activarse sin un mecanismo MA asociado.")
        return self


class DataSourceReference(StrictTenderModel):
    """Referencia versionable a un maestro o dataset operativo."""

    source_id: str = Field(min_length=1)
    path: str = Field(min_length=1)
    schema_id: str = Field(min_length=1)
    required: bool = True
    description: str | None = None


class ElectricalPointConfig(StrictTenderModel):
    """Punto eléctrico parametrizado sin acoplarlo a una licitación concreta."""

    point_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_]*$")
    official_name: str = Field(min_length=1)
    tension_kv: int = Field(gt=0)
    roles: tuple[ElectricalPointRole, ...]
    aliases: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_point(self) -> ElectricalPointConfig:
        if not self.roles:
            raise ValueError("Un punto eléctrico debe declarar al menos un rol.")
        if len(self.roles) != len(set(self.roles)):
            raise ValueError(f"El punto {self.point_id!r} contiene roles duplicados.")
        normalized_aliases = tuple(alias.casefold() for alias in self.aliases)
        if len(normalized_aliases) != len(set(normalized_aliases)):
            raise ValueError(f"El punto {self.point_id!r} contiene alias duplicados.")
        return self


class TenderZoneConfig(StrictTenderModel):
    """Zona y catálogos eléctricos aplicables a una licitación."""

    zone_id: str = Field(pattern=r"^Z[1-9][0-9]*$")
    offer_point_ids: tuple[str, ...]
    purchase_points_source_id: str | None = None
    withdrawal_points_source_id: str | None = None
    distributor_ids: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_offer_points(self) -> TenderZoneConfig:
        if not self.offer_point_ids:
            raise ValueError(f"La zona {self.zone_id} debe declarar puntos de oferta.")
        if len(self.offer_point_ids) != len(set(self.offer_point_ids)):
            raise ValueError(f"La zona {self.zone_id} repite puntos de oferta.")
        return self


class DistributorConfig(StrictTenderModel):
    """Distribuidora y política de asignación aplicable."""

    distributor_id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_]*$")
    name: str = Field(min_length=1)
    zone_ids: tuple[str, ...]
    proration_method: ProrationMethod
    allocation_source_id: str | None = None
    direct_assignment: bool = False

    @model_validator(mode="after")
    def validate_proration(self) -> DistributorConfig:
        if not self.zone_ids:
            raise ValueError(f"La distribuidora {self.distributor_id} no declara zonas.")
        if self.proration_method == ProrationMethod.DIRECT and not self.direct_assignment:
            raise ValueError(
                f"La distribuidora {self.distributor_id} usa direct pero "
                "direct_assignment es false."
            )
        if (
            self.proration_method in {ProrationMethod.MCYF, ProrationMethod.CONTRACT_TABLE}
            and self.allocation_source_id is None
        ):
            raise ValueError(
                f"La distribuidora {self.distributor_id} requiere allocation_source_id."
            )
        return self


class TimeSegmentConfig(StrictTenderModel):
    """Segmento horario contractual reutilizable por bloques."""

    segment_id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_]*$")
    name: str = Field(min_length=1)
    definition: str = Field(min_length=1)
    calendar_source_id: str | None = None


class SupplyBlockConfig(StrictTenderModel):
    """Bloque o subbloque licitado."""

    block_id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_]*$")
    name: str = Field(min_length=1)
    segment_ids: tuple[str, ...]
    parent_block_id: str | None = None
    quantity_type: QuantityType = QuantityType.NOT_DECLARED
    base_quantity_gwh: Decimal | None = Field(default=None, ge=Decimal("0"))
    variable_quantity_gwh: Decimal | None = Field(default=None, ge=Decimal("0"))

    @model_validator(mode="after")
    def validate_quantity(self) -> SupplyBlockConfig:
        if not self.segment_ids:
            raise ValueError(f"El bloque {self.block_id} no declara segmentos horarios.")
        if self.quantity_type == QuantityType.BASE and self.base_quantity_gwh is None:
            raise ValueError(f"El bloque {self.block_id} requiere base_quantity_gwh.")
        if self.quantity_type == QuantityType.VARIABLE and self.variable_quantity_gwh is None:
            raise ValueError(f"El bloque {self.block_id} requiere variable_quantity_gwh.")
        if self.quantity_type == QuantityType.COMBINED and (
            self.base_quantity_gwh is None or self.variable_quantity_gwh is None
        ):
            raise ValueError(
                f"El bloque {self.block_id} combinado requiere cantidades base y variable."
            )
        return self


class OfferGroupConfig(StrictTenderModel):
    """Regla de agrupación de bloques dentro de una oferta."""

    offer_id: str = Field(pattern=r"^[A-Z0-9][A-Z0-9_]*$")
    block_ids: tuple[str, ...]
    grouping_rule: str = Field(min_length=1)
    independent: bool

    @model_validator(mode="after")
    def validate_blocks(self) -> OfferGroupConfig:
        if not self.block_ids:
            raise ValueError(f"La oferta {self.offer_id} no declara bloques.")
        if len(self.block_ids) != len(set(self.block_ids)):
            raise ValueError(f"La oferta {self.offer_id} repite bloques.")
        return self


class AwardConfig(StrictTenderModel):
    """Resultado adjudicado necesario para reproducir el contrato."""

    supplier_id: str = Field(min_length=1)
    supplier_name: str = Field(min_length=1)
    awarded_offer_ids: tuple[str, ...]
    price_usd_mwh: Decimal = Field(gt=Decimal("0"))
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    award_source_id: str = Field(min_length=1)


class EnergyTransformationConfig(StrictTenderModel):
    """Transformaciones energéticas habilitadas por las Bases."""

    eij_enabled: bool
    fpz_enabled: bool
    reference_factor_enabled: bool
    loss_factor_enabled: bool
    modulation_enabled: bool
    dvc_enabled: bool
    formula_eij: str | None = None
    formula_equivalent_energy: str | None = None
    formula_dvc: str | None = None

    @model_validator(mode="after")
    def validate_formulas(self) -> EnergyTransformationConfig:
        if self.dvc_enabled and not self.formula_dvc:
            raise ValueError("DVC habilitado debe declarar formula_dvc.")
        if self.modulation_enabled and not self.formula_equivalent_energy:
            raise ValueError("Modulación habilitada debe declarar formula_equivalent_energy.")
        return self


class TenderSpecification(StrictTenderModel):
    """Entidad licitación completa y reutilizable por distintos contratos."""

    schema_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    tender_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_]*$")
    name: str = Field(min_length=1)
    status: TenderStatus
    process_type: TenderProcessType
    supply_start: date
    supply_end: date
    capabilities: TenderCapabilities
    data_sources: tuple[DataSourceReference, ...]
    electrical_points: tuple[ElectricalPointConfig, ...]
    zones: tuple[TenderZoneConfig, ...]
    distributors: tuple[DistributorConfig, ...] = ()
    time_segments: tuple[TimeSegmentConfig, ...]
    blocks: tuple[SupplyBlockConfig, ...]
    offers: tuple[OfferGroupConfig, ...]
    award: AwardConfig | None = None
    energy_transformation: EnergyTransformationConfig

    @model_validator(mode="after")
    def validate_specification(self) -> TenderSpecification:
        if self.supply_start > self.supply_end:
            raise ValueError("El inicio de suministro supera el término.")

        self._require_unique("source_id", self.data_sources)
        self._require_unique("point_id", self.electrical_points)
        self._require_unique("zone_id", self.zones)
        self._require_unique("distributor_id", self.distributors)
        self._require_unique("segment_id", self.time_segments)
        self._require_unique("block_id", self.blocks)
        self._require_unique("offer_id", self.offers)

        source_ids = {item.source_id for item in self.data_sources}
        point_by_id = {item.point_id: item for item in self.electrical_points}
        zone_ids = {item.zone_id for item in self.zones}
        distributor_ids = {item.distributor_id for item in self.distributors}
        segment_ids = {item.segment_id for item in self.time_segments}
        block_ids = {item.block_id for item in self.blocks}
        offer_ids = {item.offer_id for item in self.offers}

        for zone in self.zones:
            unknown_points = set(zone.offer_point_ids) - point_by_id.keys()
            if unknown_points:
                raise ValueError(
                    f"La zona {zone.zone_id} referencia puntos desconocidos: "
                    f"{sorted(unknown_points)}."
                )
            invalid_roles = [
                point_id
                for point_id in zone.offer_point_ids
                if ElectricalPointRole.OFFER not in point_by_id[point_id].roles
            ]
            if invalid_roles:
                raise ValueError(
                    f"La zona {zone.zone_id} usa puntos sin rol offer: {invalid_roles}."
                )
            for source_id in (
                zone.purchase_points_source_id,
                zone.withdrawal_points_source_id,
            ):
                if source_id is not None and source_id not in source_ids:
                    raise ValueError(
                        f"La zona {zone.zone_id} referencia source_id desconocido: {source_id}."
                    )
            unknown_distributors = set(zone.distributor_ids) - distributor_ids
            if unknown_distributors:
                raise ValueError(
                    f"La zona {zone.zone_id} referencia distribuidoras desconocidas: "
                    f"{sorted(unknown_distributors)}."
                )

        for distributor in self.distributors:
            unknown_zones = set(distributor.zone_ids) - zone_ids
            if unknown_zones:
                raise ValueError(
                    f"La distribuidora {distributor.distributor_id} referencia zonas "
                    f"desconocidas: {sorted(unknown_zones)}."
                )
            if (
                distributor.allocation_source_id is not None
                and distributor.allocation_source_id not in source_ids
            ):
                raise ValueError(
                    f"La distribuidora {distributor.distributor_id} referencia un "
                    "allocation_source_id desconocido."
                )

        for block in self.blocks:
            unknown_segments = set(block.segment_ids) - segment_ids
            if unknown_segments:
                raise ValueError(
                    f"El bloque {block.block_id} referencia segmentos desconocidos: "
                    f"{sorted(unknown_segments)}."
                )
            if block.parent_block_id is not None and block.parent_block_id not in block_ids:
                raise ValueError(
                    f"El bloque {block.block_id} referencia parent_block_id desconocido."
                )

        for offer in self.offers:
            unknown_blocks = set(offer.block_ids) - block_ids
            if unknown_blocks:
                raise ValueError(
                    f"La oferta {offer.offer_id} referencia bloques desconocidos: "
                    f"{sorted(unknown_blocks)}."
                )

        if self.award is not None:
            unknown_offers = set(self.award.awarded_offer_ids) - offer_ids
            if unknown_offers:
                raise ValueError(
                    f"La adjudicación referencia ofertas desconocidas: {sorted(unknown_offers)}."
                )
            if self.award.award_source_id not in source_ids:
                raise ValueError("La adjudicación referencia award_source_id desconocido.")

        if (self.capabilities.ma_enabled or self.capabilities.dvc_enabled) and (
            self.process_type != TenderProcessType.EXCEPTIONAL_SHORT_TERM_135_QUINQUIES
        ):
            raise ValueError("MA/DVC solo puede activarse en un proceso excepcional configurado.")
        if self.capabilities.dvc_enabled != self.energy_transformation.dvc_enabled:
            raise ValueError("La capacidad DVC y la transformación energética deben coincidir.")
        return self

    @staticmethod
    def _require_unique(field_name: str, values: Sequence[StrictTenderModel]) -> None:
        identifiers = [str(getattr(item, field_name)) for item in values]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError(f"Identificadores duplicados para {field_name}.")

    def data_source(self, source_id: str) -> DataSourceReference:
        """Obtiene una fuente declarada por su identificador estable."""

        for source in self.data_sources:
            if source.source_id == source_id:
                return source
        raise ValueError(f"Fuente de datos desconocida: {source_id!r}.")

    def distributor(self, distributor_id: str) -> DistributorConfig:
        """Obtiene una distribuidora declarada por su identificador estable."""

        for distributor in self.distributors:
            if distributor.distributor_id == distributor_id:
                return distributor
        raise ValueError(f"Distribuidora desconocida: {distributor_id!r}.")

    @property
    def zone_ids(self) -> tuple[str, ...]:
        return tuple(zone.zone_id for zone in self.zones)

    @property
    def offer_point_ids(self) -> tuple[str, ...]:
        return tuple(point_id for zone in self.zones for point_id in zone.offer_point_ids)


__all__ = [
    "AwardConfig",
    "DataSourceReference",
    "DistributorConfig",
    "ElectricalPointConfig",
    "ElectricalPointRole",
    "EnergyTransformationConfig",
    "OfferGroupConfig",
    "ProrationMethod",
    "QuantityType",
    "SupplyBlockConfig",
    "TenderCapabilities",
    "TenderProcessType",
    "TenderSpecification",
    "TenderStatus",
    "TenderZoneConfig",
    "TimeSegmentConfig",
]
