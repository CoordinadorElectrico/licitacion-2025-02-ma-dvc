"""Evaluación determinística de presupuestos de rendimiento."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from ..domain.performance import BudgetOperator, PerformanceBudgetConfig
from ..infrastructure.config import load_toml_object


class PerformanceCheck(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    rule_id: str
    status: Literal["PASS", "FAIL", "MISSING"]
    metric_path: str
    observed: float | None
    threshold: float
    operator: str
    unit: str


class PerformanceGateReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    budget_id: str
    status: Literal["PASS", "FAIL"]
    enforcement: str
    checks: tuple[PerformanceCheck, ...]

    @property
    def passed(self) -> bool:
        return self.status == "PASS"


def load_performance_budget(path: Path) -> PerformanceBudgetConfig:
    return PerformanceBudgetConfig.model_validate(load_toml_object(path))


def _resolve_metric(payload: Mapping[str, Any], path: str) -> object:
    current: object = payload
    for segment in path.split("."):
        if not isinstance(current, Mapping) or segment not in current:
            return None
        current = current[segment]
    return current


def evaluate_performance_budget(
    metrics: Mapping[str, Any],
    config: PerformanceBudgetConfig,
) -> PerformanceGateReport:
    checks: list[PerformanceCheck] = []
    failed = False
    for rule in config.rules:
        raw = _resolve_metric(metrics, rule.metric_path)
        observed: float | None
        if raw is None or isinstance(raw, bool):
            observed = None
        elif isinstance(raw, (int, float, str)):
            try:
                observed = float(raw)
            except ValueError:
                observed = None
        else:
            observed = None
        if observed is None:
            status: Literal["PASS", "FAIL", "MISSING"] = "MISSING"
            failed = failed or rule.required
        else:
            passed = (
                observed >= rule.threshold
                if rule.operator == BudgetOperator.GE
                else observed <= rule.threshold
            )
            status = "PASS" if passed else "FAIL"
            failed = failed or not passed
        checks.append(
            PerformanceCheck(
                rule_id=rule.rule_id,
                status=status,
                metric_path=rule.metric_path,
                observed=observed,
                threshold=rule.threshold,
                operator=rule.operator.value,
                unit=rule.unit,
            )
        )
    return PerformanceGateReport(
        budget_id=config.budget_id,
        status="FAIL" if failed else "PASS",
        enforcement=config.enforcement,
        checks=tuple(checks),
    )


__all__ = [
    "PerformanceCheck",
    "PerformanceGateReport",
    "evaluate_performance_budget",
    "load_performance_budget",
]
