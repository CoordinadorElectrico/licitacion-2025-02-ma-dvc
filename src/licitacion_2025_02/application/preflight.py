"""Validación previa a una ejecución mensual MA/DVC."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

from ..domain.period import Period, parse_period
from ..domain.workflow import StageDefinition, WorkflowStage
from .configuration_validation import validate_project_configuration
from .project_configuration import ProjectConfiguration

PreflightStatus = Literal["PASS", "WARNING", "FAIL"]


@dataclass(frozen=True, slots=True)
class PreflightCheck:
    """Resultado de una condición necesaria antes de ejecutar."""

    check_id: str
    status: PreflightStatus
    message: str
    details: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class PreflightReport:
    """Informe previo del período y del rango seleccionado."""

    contract_id: str
    period: str
    status: PreflightStatus
    checks: tuple[PreflightCheck, ...]

    @property
    def passed(self) -> bool:
        return self.status != "FAIL"

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract_id": self.contract_id,
            "period": self.period,
            "status": self.status,
            "checks": [check.to_dict() for check in self.checks],
        }


def run_preflight(
    project: ProjectConfiguration,
    period: str | Period,
    definitions: tuple[StageDefinition, ...],
) -> PreflightReport:
    """Valida contrato, configuración e insumos del rango a ejecutar."""

    parsed = parse_period(period)
    checks: list[PreflightCheck] = []

    in_supply = project.contract.supply_start <= parsed.first_day <= project.contract.supply_end
    checks.append(
        PreflightCheck(
            check_id="contract.period",
            status="PASS" if in_supply else "FAIL",
            message=(
                f"El período {parsed.iso} pertenece a la vigencia contractual."
                if in_supply
                else (
                    f"El período {parsed.iso} está fuera de la vigencia "
                    f"{project.contract.supply_start} a {project.contract.supply_end}."
                )
            ),
        )
    )

    config_report = validate_project_configuration(
        project.repo_root,
        contract_path=project.contract_path,
    )
    checks.append(
        PreflightCheck(
            check_id="configuration",
            status=config_report.status,
            message=(
                "La configuración contractual no contiene controles FAIL."
                if config_report.passed
                else "La configuración contractual contiene controles FAIL."
            ),
            details={"status": config_report.status},
        )
    )

    produced: set[Path] = set()
    missing: list[str] = []
    for definition in definitions:
        if definition.stage == WorkflowStage.PREFLIGHT:
            continue
        for input_path in definition.inputs:
            resolved = input_path.resolve()
            if resolved.is_file() or resolved in produced:
                continue
            missing.append(
                resolved.relative_to(project.repo_root).as_posix()
                if resolved.is_relative_to(project.repo_root)
                else resolved.as_posix()
            )
        produced.update(path.resolve() for path in definition.outputs)

    unique_missing = sorted(set(missing))
    checks.append(
        PreflightCheck(
            check_id="workflow.inputs",
            status="PASS" if not unique_missing else "FAIL",
            message=(
                "Todos los insumos externos y dependencias del rango están disponibles."
                if not unique_missing
                else f"Faltan {len(unique_missing)} insumos o dependencias."
            ),
            details={"missing": unique_missing},
        )
    )

    status: PreflightStatus
    if any(check.status == "FAIL" for check in checks):
        status = "FAIL"
    elif any(check.status == "WARNING" for check in checks):
        status = "WARNING"
    else:
        status = "PASS"

    return PreflightReport(
        contract_id=project.contract.contract_id,
        period=parsed.yyyymm,
        status=status,
        checks=tuple(checks),
    )


__all__ = [
    "PreflightCheck",
    "PreflightReport",
    "PreflightStatus",
    "run_preflight",
]
