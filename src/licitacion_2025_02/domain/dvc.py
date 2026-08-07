"""Cálculo puro de DVC intervalar y consolidación horaria."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from .contract import ZoneId
from .energy import (
    DEFAULT_DVC_ENERGY_CONVENTION,
    DvcEnergyConvention,
    convert_purchase_energy_to_equivalent_mwh,
)
from .modulation import calculate_modulation_factor
from .units import DecimalLike, as_decimal

DEFAULT_ZERO_ENERGY_TOLERANCE_MWH = Decimal("1e-12")


@dataclass(frozen=True, slots=True)
class DvcIntervalCalculation:
    """Magnitudes resultantes de valorizar un punto de compra en un intervalo."""

    modulation_factor: Decimal
    equivalent_energy_mwh: Decimal
    mai_usd_mwh: Decimal
    dvc_usd: Decimal


@dataclass(frozen=True, slots=True)
class DvcIntervalContribution:
    """Contribución mínima utilizada en la consolidación horaria."""

    zone: ZoneId
    interval_id: str
    equivalent_energy_mwh: Decimal
    dvc_usd: Decimal


@dataclass(frozen=True, slots=True)
class DvcHourCalculation:
    """Consolidación de DVC por hora operacional y zona."""

    interval_count_z2: int
    interval_count_z3: int
    energy_z2_mwh: Decimal
    energy_z3_mwh: Decimal
    energy_total_mwh: Decimal
    dvc_z2_usd: Decimal
    dvc_z3_usd: Decimal
    dvc_total_usd: Decimal
    equivalent_ma_z2_usd_mwh: Decimal | None
    equivalent_ma_z3_usd_mwh: Decimal | None


def value_dvc(
    equivalent_energy_mwh: DecimalLike,
    mai_usd_mwh: DecimalLike,
) -> Decimal:
    """Valoriza DVC como energía equivalente multiplicada por MAi."""

    energy = as_decimal(equivalent_energy_mwh, field_name="energia_equivalente_mwh")
    mai = as_decimal(mai_usd_mwh, field_name="mai_usd_mwh")
    return energy * mai


def calculate_dvc_interval(
    *,
    purchase_point_energy_kwh: DecimalLike,
    purchase_point_modulation: DecimalLike,
    offer_point_modulation: DecimalLike,
    mai_usd_mwh: DecimalLike,
    convention: DvcEnergyConvention = DEFAULT_DVC_ENERGY_CONVENTION,
) -> DvcIntervalCalculation:
    """Calcula factor de modulación, Eeq y DVC para un intervalo."""

    modulation_factor = calculate_modulation_factor(
        purchase_point_modulation,
        offer_point_modulation,
    )
    equivalent_energy = convert_purchase_energy_to_equivalent_mwh(
        purchase_point_energy_kwh,
        modulation_factor,
        convention=convention,
    )
    mai = as_decimal(mai_usd_mwh, field_name="mai_usd_mwh")
    return DvcIntervalCalculation(
        modulation_factor=modulation_factor,
        equivalent_energy_mwh=equivalent_energy,
        mai_usd_mwh=mai,
        dvc_usd=value_dvc(equivalent_energy, mai),
    )


def calculate_equivalent_ma(
    dvc_usd: DecimalLike,
    equivalent_energy_mwh: DecimalLike,
    *,
    zero_tolerance_mwh: DecimalLike = DEFAULT_ZERO_ENERGY_TOLERANCE_MWH,
) -> Decimal | None:
    """Calcula MA equivalente o ``None`` cuando la energía es nula."""

    dvc = as_decimal(dvc_usd, field_name="dvc_usd")
    energy = as_decimal(equivalent_energy_mwh, field_name="energia_equivalente_mwh")
    tolerance = as_decimal(zero_tolerance_mwh, field_name="tolerancia_energia_cero")
    if tolerance < 0:
        raise ValueError("La tolerancia de energía cero no puede ser negativa.")
    if abs(energy) <= tolerance:
        return None
    return dvc / energy


def aggregate_dvc_hour(
    contributions: Iterable[DvcIntervalContribution],
    *,
    zero_tolerance_mwh: DecimalLike = DEFAULT_ZERO_ENERGY_TOLERANCE_MWH,
) -> DvcHourCalculation:
    """Consolida contribuciones ya valorizadas, sin recalcular intervalos."""

    interval_ids: dict[ZoneId, set[str]] = {ZoneId.Z2: set(), ZoneId.Z3: set()}
    energy: dict[ZoneId, Decimal] = {
        ZoneId.Z2: Decimal("0"),
        ZoneId.Z3: Decimal("0"),
    }
    dvc: dict[ZoneId, Decimal] = {
        ZoneId.Z2: Decimal("0"),
        ZoneId.Z3: Decimal("0"),
    }

    for contribution in contributions:
        interval_ids[contribution.zone].add(contribution.interval_id)
        energy[contribution.zone] += contribution.equivalent_energy_mwh
        dvc[contribution.zone] += contribution.dvc_usd

    energy_total = energy[ZoneId.Z2] + energy[ZoneId.Z3]
    dvc_total = dvc[ZoneId.Z2] + dvc[ZoneId.Z3]
    return DvcHourCalculation(
        interval_count_z2=len(interval_ids[ZoneId.Z2]),
        interval_count_z3=len(interval_ids[ZoneId.Z3]),
        energy_z2_mwh=energy[ZoneId.Z2],
        energy_z3_mwh=energy[ZoneId.Z3],
        energy_total_mwh=energy_total,
        dvc_z2_usd=dvc[ZoneId.Z2],
        dvc_z3_usd=dvc[ZoneId.Z3],
        dvc_total_usd=dvc_total,
        equivalent_ma_z2_usd_mwh=calculate_equivalent_ma(
            dvc[ZoneId.Z2],
            energy[ZoneId.Z2],
            zero_tolerance_mwh=zero_tolerance_mwh,
        ),
        equivalent_ma_z3_usd_mwh=calculate_equivalent_ma(
            dvc[ZoneId.Z3],
            energy[ZoneId.Z3],
            zero_tolerance_mwh=zero_tolerance_mwh,
        ),
    )


__all__ = [
    "DEFAULT_ZERO_ENERGY_TOLERANCE_MWH",
    "DvcHourCalculation",
    "DvcIntervalCalculation",
    "DvcIntervalContribution",
    "aggregate_dvc_hour",
    "calculate_dvc_interval",
    "calculate_equivalent_ma",
    "value_dvc",
]
