"""Servicios de aplicación para construir energía equivalente y DVC."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from ..domain.artifacts import DVCHourV2, DVCIntervalV2
from ..domain.contract import DvcConfig, ZoneId
from ..domain.dvc import (
    DvcIntervalContribution,
    aggregate_dvc_hour,
    calculate_dvc_interval,
)
from ..domain.energy import convention_from_values
from ..domain.losses import apply_loss_factor
from ..domain.referencing import (
    ReferenceFactor,
    ReferenceRestrictionResult,
    apply_purchase_point_restrictions,
    distribute_by_reference_factor,
)
from ..domain.units import DecimalLike, as_decimal


@dataclass(frozen=True, slots=True)
class PurchasePointEnergyCalculation:
    """Resultado auditable de FR, restricciones y pérdidas para un punto."""

    purchase_point: str
    original_reference_factor: Decimal
    adjusted_reference_factor: Decimal
    energy_before_losses_kwh: Decimal
    loss_factor: Decimal
    purchase_point_energy_kwh: Decimal


@dataclass(frozen=True, slots=True)
class PurchasePointDistributionCalculation:
    """Distribución completa de un retiro asignado entre puntos de compra."""

    restriction: ReferenceRestrictionResult
    points: tuple[PurchasePointEnergyCalculation, ...]


def calculate_purchase_point_distribution(
    *,
    assigned_energy_kwh: DecimalLike,
    reference_factors: Iterable[ReferenceFactor],
    loss_factor: DecimalLike,
    allowed_purchase_points: Iterable[str] | None,
    dvc_config: DvcConfig,
) -> PurchasePointDistributionCalculation:
    """Aplica restricciones FR, distribución y pérdidas sin efectos laterales."""

    restriction = apply_purchase_point_restrictions(
        reference_factors,
        allowed_purchase_points=allowed_purchase_points,
        sum_tolerance=dvc_config.reference_sum_tolerance,
    )
    allocations = distribute_by_reference_factor(
        assigned_energy_kwh,
        restriction.entries,
    )
    adjusted_by_point = {entry.purchase_point: entry for entry in restriction.entries}
    parsed_loss = as_decimal(loss_factor, field_name="factor_perdidas")

    points = tuple(
        PurchasePointEnergyCalculation(
            purchase_point=allocation.purchase_point,
            original_reference_factor=adjusted_by_point[allocation.purchase_point].original_factor,
            adjusted_reference_factor=allocation.reference_factor,
            energy_before_losses_kwh=allocation.energy_before_losses_kwh,
            loss_factor=parsed_loss,
            purchase_point_energy_kwh=apply_loss_factor(
                allocation.energy_before_losses_kwh,
                parsed_loss,
            ),
        )
        for allocation in allocations
    )
    return PurchasePointDistributionCalculation(
        restriction=restriction,
        points=points,
    )


def calculate_dvc_interval_record(
    *,
    operational_fields: Mapping[str, Any],
    period: str,
    zone: ZoneId | str,
    purchase_point: str,
    purchase_point_energy_kwh: DecimalLike,
    purchase_point_modulation: DecimalLike,
    offer_point_modulation: DecimalLike,
    mai_usd_mwh: DecimalLike,
    source_rows_count: int,
    methodology: str,
    dvc_config: DvcConfig,
) -> DVCIntervalV2:
    """Calcula y valida una fila canónica de DVC intervalar."""

    parsed_zone = ZoneId(str(zone).upper())
    result = calculate_dvc_interval(
        purchase_point_energy_kwh=purchase_point_energy_kwh,
        purchase_point_modulation=purchase_point_modulation,
        offer_point_modulation=offer_point_modulation,
        mai_usd_mwh=mai_usd_mwh,
        convention=convention_from_values(
            kwh_per_mwh=dvc_config.kwh_per_mwh,
            withdrawal_sign_multiplier=dvc_config.withdrawal_sign_multiplier,
        ),
    )
    return DVCIntervalV2.model_validate(
        {
            **dict(operational_fields),
            "periodo": period,
            "zona": parsed_zone,
            "barra_punto_compra": purchase_point,
            "energia_punto_compra_kwh": purchase_point_energy_kwh,
            "fm_punto_compra": purchase_point_modulation,
            "fm_punto_oferta": offer_point_modulation,
            "factor_modulacion": result.modulation_factor,
            "energia_equivalente_mwh": result.equivalent_energy_mwh,
            "mai_usd_mwh": result.mai_usd_mwh,
            "dvc_usd": result.dvc_usd,
            "source_rows_count": source_rows_count,
            "metodologia_calculo": methodology,
        }
    )


def aggregate_dvc_hour_records(
    records: Iterable[DVCIntervalV2],
    *,
    period: str,
    hour_month_by_key: Mapping[tuple[date, int], int],
    methodology: str,
    dvc_config: DvcConfig,
) -> tuple[DVCHourV2, ...]:
    """Consolida artefactos DVC intervalares después de valorizarlos."""

    grouped: defaultdict[tuple[date, int], list[DVCIntervalV2]] = defaultdict(list)
    for record in records:
        grouped[(record.fecha_operacional, record.hora_operacional)].append(record)

    output: list[DVCHourV2] = []
    for key in sorted(grouped, key=lambda item: (item[0], item[1])):
        date_value, hour_value = key
        calculation = aggregate_dvc_hour(
            (
                DvcIntervalContribution(
                    zone=record.zona,
                    interval_id=record.intervalo_operacional,
                    equivalent_energy_mwh=record.energia_equivalente_mwh,
                    dvc_usd=record.dvc_usd,
                )
                for record in grouped[key]
            ),
            zero_tolerance_mwh=dvc_config.zero_energy_tolerance_mwh,
        )
        timestamp = None if hour_value > 24 else f"{date_value.isoformat()}T{hour_value - 1:02d}:00"
        output.append(
            DVCHourV2(
                periodo=period,
                fecha_operacional=date_value,
                hora_operacional=hour_value,
                hora_mes_operacional=hour_month_by_key[key],
                timestamp_referencia_hora=timestamp,
                timestamp_referencia_ambigua=hour_value > 24,
                intervalos_z2=calculation.interval_count_z2,
                intervalos_z3=calculation.interval_count_z3,
                energia_equivalente_z2_mwh=calculation.energy_z2_mwh,
                energia_equivalente_z3_mwh=calculation.energy_z3_mwh,
                energia_equivalente_total_mwh=calculation.energy_total_mwh,
                dvc_z2_usd=calculation.dvc_z2_usd,
                dvc_z3_usd=calculation.dvc_z3_usd,
                dvc_total_usd=calculation.dvc_total_usd,
                mai_equivalente_z2_usd_mwh=calculation.equivalent_ma_z2_usd_mwh,
                mai_equivalente_z3_usd_mwh=calculation.equivalent_ma_z3_usd_mwh,
                metodologia_calculo=methodology,
            )
        )
    return tuple(output)


__all__ = [
    "PurchasePointDistributionCalculation",
    "PurchasePointEnergyCalculation",
    "aggregate_dvc_hour_records",
    "calculate_dvc_interval_record",
    "calculate_purchase_point_distribution",
]
