"""Distribución de energía mediante factores de referenciación."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from .errors import DataContractError
from .units import DecimalLike, as_decimal

DEFAULT_REFERENCE_SUM_TOLERANCE = Decimal("1e-6")


@dataclass(frozen=True, slots=True)
class ReferenceFactor:
    """Factor de referenciación asociado a un punto de compra."""

    purchase_point: str
    factor: Decimal


@dataclass(frozen=True, slots=True)
class RestrictedReferenceFactor:
    """Factor original y factor resultante después de una restricción."""

    purchase_point: str
    original_factor: Decimal
    adjusted_factor: Decimal


@dataclass(frozen=True, slots=True)
class ReferenceRestrictionResult:
    """Resultado auditable de restringir y, cuando corresponde, reescalar FR."""

    entries: tuple[RestrictedReferenceFactor, ...]
    original_sum: Decimal
    enabled_sum: Decimal
    adjusted_sum: Decimal
    restriction_applied: bool


@dataclass(frozen=True, slots=True)
class PurchasePointAllocation:
    """Energía distribuida a un punto de compra antes de pérdidas."""

    purchase_point: str
    reference_factor: Decimal
    energy_before_losses_kwh: Decimal


def _canonical_entries(entries: Iterable[ReferenceFactor]) -> tuple[ReferenceFactor, ...]:
    aggregated: defaultdict[str, Decimal] = defaultdict(lambda: Decimal("0"))

    for entry in entries:
        purchase_point = entry.purchase_point.strip()
        if not purchase_point:
            raise DataContractError("El punto de compra del factor FR no puede estar vacío.")

        factor = as_decimal(entry.factor, field_name=f"fr[{purchase_point}]")
        if factor < 0:
            raise DataContractError(
                f"El factor FR no puede ser negativo: {purchase_point}={factor}."
            )
        aggregated[purchase_point] += factor

    if not aggregated:
        raise DataContractError("La distribución FR no contiene entradas.")

    return tuple(
        ReferenceFactor(purchase_point=point, factor=factor)
        for point, factor in sorted(aggregated.items())
    )


def validate_reference_sum(
    entries: Iterable[ReferenceFactor | RestrictedReferenceFactor],
    *,
    tolerance: DecimalLike = DEFAULT_REFERENCE_SUM_TOLERANCE,
) -> Decimal:
    """Exige que la suma de factores ajustados sea igual a uno."""

    parsed_tolerance = as_decimal(tolerance, field_name="tolerancia_suma_fr")
    if parsed_tolerance < 0:
        raise ValueError("La tolerancia de suma FR no puede ser negativa.")

    total = sum(
        (
            entry.adjusted_factor if isinstance(entry, RestrictedReferenceFactor) else entry.factor
            for entry in entries
        ),
        start=Decimal("0"),
    )
    if abs(total - Decimal("1")) > parsed_tolerance:
        raise DataContractError(
            "La suma final de factores FR debe ser uno: "
            f"observado={total}, tolerancia={parsed_tolerance}."
        )
    return total


def apply_purchase_point_restrictions(
    entries: Iterable[ReferenceFactor],
    *,
    allowed_purchase_points: Iterable[str] | None = None,
    sum_tolerance: DecimalLike = DEFAULT_REFERENCE_SUM_TOLERANCE,
) -> ReferenceRestrictionResult:
    """Aplica restricciones de puntos de compra y reescala la distribución habilitada.

    Si ``allowed_purchase_points`` es ``None``, se conserva la distribución original.
    Cuando se suministra un catálogo permitido, los factores no habilitados se llevan a
    cero y los habilitados se normalizan para sumar uno.
    """

    canonical = _canonical_entries(entries)
    original_sum = sum((entry.factor for entry in canonical), start=Decimal("0"))

    if allowed_purchase_points is None:
        adjusted = tuple(
            RestrictedReferenceFactor(
                purchase_point=entry.purchase_point,
                original_factor=entry.factor,
                adjusted_factor=entry.factor,
            )
            for entry in canonical
        )
        adjusted_sum = validate_reference_sum(adjusted, tolerance=sum_tolerance)
        return ReferenceRestrictionResult(
            entries=adjusted,
            original_sum=original_sum,
            enabled_sum=original_sum,
            adjusted_sum=adjusted_sum,
            restriction_applied=False,
        )

    allowed = {point.strip() for point in allowed_purchase_points if point.strip()}
    if not allowed:
        raise DataContractError(
            "La restricción de puntos de compra no contiene barras habilitadas."
        )

    enabled_sum = sum(
        (entry.factor for entry in canonical if entry.purchase_point in allowed),
        start=Decimal("0"),
    )
    if enabled_sum <= 0:
        raise DataContractError(
            "La distribución FR no tiene factores positivos en los puntos de compra habilitados."
        )

    adjusted = tuple(
        RestrictedReferenceFactor(
            purchase_point=entry.purchase_point,
            original_factor=entry.factor,
            adjusted_factor=(
                entry.factor / enabled_sum if entry.purchase_point in allowed else Decimal("0")
            ),
        )
        for entry in canonical
    )
    adjusted_sum = validate_reference_sum(adjusted, tolerance=sum_tolerance)
    return ReferenceRestrictionResult(
        entries=adjusted,
        original_sum=original_sum,
        enabled_sum=enabled_sum,
        adjusted_sum=adjusted_sum,
        restriction_applied=True,
    )


def distribute_by_reference_factor(
    assigned_energy_kwh: DecimalLike,
    entries: Iterable[RestrictedReferenceFactor | ReferenceFactor],
) -> tuple[PurchasePointAllocation, ...]:
    """Distribuye la energía asignada por punto de compra antes de pérdidas."""

    energy = as_decimal(assigned_energy_kwh, field_name="energia_asignada_kwh")
    result: list[PurchasePointAllocation] = []

    for entry in entries:
        factor = (
            entry.adjusted_factor if isinstance(entry, RestrictedReferenceFactor) else entry.factor
        )
        if factor <= 0:
            continue
        result.append(
            PurchasePointAllocation(
                purchase_point=entry.purchase_point,
                reference_factor=factor,
                energy_before_losses_kwh=energy * factor,
            )
        )

    if not result:
        raise DataContractError("La distribución FR no produjo energía en ningún punto de compra.")
    return tuple(result)


__all__ = [
    "DEFAULT_REFERENCE_SUM_TOLERANCE",
    "PurchasePointAllocation",
    "ReferenceFactor",
    "ReferenceRestrictionResult",
    "RestrictedReferenceFactor",
    "apply_purchase_point_restrictions",
    "distribute_by_reference_factor",
    "validate_reference_sum",
]
