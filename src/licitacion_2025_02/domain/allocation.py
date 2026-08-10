"""Reglas puras de asignación de energía a un contrato de suministro."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from .errors import DataContractError
from .units import DecimalLike, as_decimal

FACTOR_TOLERANCE = Decimal("1e-9")


@dataclass(frozen=True, slots=True)
class AssignmentResult:
    """Resultado determinístico de aplicar un factor de asignación."""

    source_energy_kwh: Decimal
    assignment_factor: Decimal
    assigned_energy_kwh: Decimal


def validate_assignment_factor(
    factor: DecimalLike,
    *,
    tolerance: DecimalLike = FACTOR_TOLERANCE,
) -> Decimal:
    """Valida un factor de asignación contractual en el rango [0, 1]."""

    parsed = as_decimal(factor, field_name="factor_asignacion")
    parsed_tolerance = as_decimal(tolerance, field_name="tolerancia_factor")

    if parsed_tolerance < 0:
        raise ValueError("La tolerancia del factor no puede ser negativa.")
    if parsed < -parsed_tolerance or parsed > Decimal("1") + parsed_tolerance:
        raise DataContractError(
            f"factor_asignacion debe pertenecer al rango [0, 1]: observado={parsed}."
        )

    if abs(parsed) <= parsed_tolerance:
        return Decimal("0")
    if abs(parsed - Decimal("1")) <= parsed_tolerance:
        return Decimal("1")
    return parsed


def assign_contract_energy(
    source_energy_kwh: DecimalLike,
    assignment_factor: DecimalLike,
    *,
    tolerance: DecimalLike = FACTOR_TOLERANCE,
) -> Decimal:
    """Calcula la energía atribuible al contrato, preservando el signo fuente."""

    energy = as_decimal(source_energy_kwh, field_name="energia_retiro_original_kwh")
    factor = validate_assignment_factor(assignment_factor, tolerance=tolerance)
    return energy * factor


def calculate_assignment(
    source_energy_kwh: DecimalLike,
    assignment_factor: DecimalLike,
    *,
    tolerance: DecimalLike = FACTOR_TOLERANCE,
) -> AssignmentResult:
    """Entrega energía fuente, factor validado y energía asignada."""

    energy = as_decimal(source_energy_kwh, field_name="energia_retiro_original_kwh")
    factor = validate_assignment_factor(assignment_factor, tolerance=tolerance)
    return AssignmentResult(
        source_energy_kwh=energy,
        assignment_factor=factor,
        assigned_energy_kwh=energy * factor,
    )


__all__ = [
    "FACTOR_TOLERANCE",
    "AssignmentResult",
    "assign_contract_energy",
    "calculate_assignment",
    "validate_assignment_factor",
]
