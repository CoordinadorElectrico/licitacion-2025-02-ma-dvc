"""Contratos para presupuestos de rendimiento reproducibles."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictPerformanceModel(BaseModel):
    """Base estricta e inmutable para políticas de rendimiento."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class BudgetOperator(StrEnum):
    """Operadores admitidos por una regla de presupuesto."""

    GE = "ge"
    LE = "le"


class PerformanceBudgetRule(StrictPerformanceModel):
    """Umbral absoluto aplicable a una métrica de una corrida."""

    rule_id: str = Field(min_length=1)
    metric_path: str = Field(min_length=1)
    operator: BudgetOperator
    threshold: float
    required: bool = True
    unit: str = Field(min_length=1)


class ComparativeAcceptance(StrictPerformanceModel):
    """Criterios formales de comparación v0.3 frente a v0.4."""

    formal_phase: int = Field(ge=1)
    same_machine_required: bool
    same_inputs_required: bool
    cold_and_warm_runs_required: bool
    repetitions_per_mode: int = Field(ge=2)
    core_workflow_duration_ratio_max: float = Field(gt=0)
    immutable_total_duration_ratio_max: float = Field(gt=0)
    critical_stage_regression_allowed: bool
    final_uat_phase: int = Field(ge=1)


class PerformanceBudgetConfig(StrictPerformanceModel):
    """Política versionada de rendimiento para una release."""

    schema_version: str
    budget_id: str
    description: str
    enforcement: Literal["record_only", "publish"]
    rules: tuple[PerformanceBudgetRule, ...]
    comparative_acceptance: ComparativeAcceptance


__all__ = [
    "BudgetOperator",
    "ComparativeAcceptance",
    "PerformanceBudgetConfig",
    "PerformanceBudgetRule",
]
