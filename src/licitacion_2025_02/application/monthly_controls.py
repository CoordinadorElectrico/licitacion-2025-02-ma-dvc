"""Adaptador del workflow mensual al framework formal de controles."""

from __future__ import annotations

from typing import Literal

from ..domain.period import Period
from ..domain.validation import ValidationCheck, ValidationReport
from .formal_validation import ValidationRuntimeContext, run_formal_validation
from .monthly_workflow import MonthlyPaths
from .project_configuration import ProjectConfiguration

ControlStatus = Literal["PASS", "WARNING", "FAIL"]
MonthlyCheck = ValidationCheck
MonthlyControlReport = ValidationReport


def run_monthly_controls(
    project: ProjectConfiguration,
    period: str | Period,
    paths: MonthlyPaths,
    *,
    run_id: str | None = None,
    runtime: ValidationRuntimeContext | None = None,
) -> MonthlyControlReport:
    """Ejecuta controles productivos y persiste JSON, CSV y Excel."""

    return run_formal_validation(
        project,
        period,
        paths,
        run_id=run_id,
        runtime=runtime,
    )


__all__ = [
    "ControlStatus",
    "MonthlyCheck",
    "MonthlyControlReport",
    "run_monthly_controls",
]
