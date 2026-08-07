"""Compilación de ruteos estáticos de energía hacia puntos de compra."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from ..domain.contract import DvcConfig
from ..domain.referencing import ReferenceFactor
from ..domain.units import DecimalLike, as_decimal
from .dvc_engine import calculate_purchase_point_distribution


@dataclass(frozen=True, slots=True)
class CompiledRoutePoint:
    """Multiplicadores estáticos para un punto de compra."""

    purchase_point: str
    original_reference_factor: Decimal
    adjusted_reference_factor: Decimal
    loss_factor: Decimal
    total_multiplier: Decimal
    total_multiplier_float: float


@dataclass(frozen=True, slots=True)
class CompiledPurchaseRoute:
    """Ruteo validado una sola vez y reutilizable para millones de filas."""

    restriction_applied: bool
    original_sum: Decimal
    enabled_sum: Decimal
    adjusted_sum: Decimal
    points: tuple[CompiledRoutePoint, ...]


def compile_purchase_route(
    *,
    reference_factors: Iterable[tuple[str, DecimalLike]],
    loss_factor: DecimalLike,
    allowed_purchase_points: Iterable[str] | None,
    dvc_config: DvcConfig,
) -> CompiledPurchaseRoute:
    """Compila un ruteo lineal usando una energía unitaria.

    Las reglas de restricciones, reescalado FR y pérdidas son lineales. Por
    ello se validan una sola vez con energía igual a uno y el resultado se
    reutiliza como multiplicador por cada fila operacional.
    """

    parsed_loss = as_decimal(loss_factor, field_name="factor_perdidas")
    distribution = calculate_purchase_point_distribution(
        assigned_energy_kwh=Decimal("1"),
        reference_factors=tuple(
            ReferenceFactor(point, as_decimal(factor, field_name="fr"))
            for point, factor in reference_factors
        ),
        loss_factor=parsed_loss,
        allowed_purchase_points=allowed_purchase_points,
        dvc_config=dvc_config,
    )
    points = tuple(
        CompiledRoutePoint(
            purchase_point=point.purchase_point,
            original_reference_factor=point.original_reference_factor,
            adjusted_reference_factor=point.adjusted_reference_factor,
            loss_factor=point.loss_factor,
            total_multiplier=point.purchase_point_energy_kwh,
            total_multiplier_float=float(point.purchase_point_energy_kwh),
        )
        for point in distribution.points
    )
    return CompiledPurchaseRoute(
        restriction_applied=distribution.restriction.restriction_applied,
        original_sum=distribution.restriction.original_sum,
        enabled_sum=distribution.restriction.enabled_sum,
        adjusted_sum=distribution.restriction.adjusted_sum,
        points=points,
    )


__all__ = [
    "CompiledPurchaseRoute",
    "CompiledRoutePoint",
    "compile_purchase_route",
]
