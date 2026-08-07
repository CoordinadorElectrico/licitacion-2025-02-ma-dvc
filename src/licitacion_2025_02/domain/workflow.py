"""Tipos del grafo mensual de ejecución MA/DVC."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path
from typing import Literal


class WorkflowStage(StrEnum):
    """Etapas estables expuestas por el CLI mensual."""

    PREFLIGHT = "preflight"
    MA = "ma"
    WITHDRAWALS = "retiros"
    DX_ALLOCATION = "asignacion_dx"
    ASSIGNED_WITHDRAWALS = "retiros_asignados"
    REFERENCE_FACTORS = "fr"
    LOSSES = "perdidas"
    PURCHASE_POINT_ENERGY = "energia_punto_compra"
    DVC = "dvc"
    CONTROLS = "controles"
    REPORTS = "reportes"


WORKFLOW_ORDER: tuple[WorkflowStage, ...] = (
    WorkflowStage.PREFLIGHT,
    WorkflowStage.MA,
    WorkflowStage.WITHDRAWALS,
    WorkflowStage.DX_ALLOCATION,
    WorkflowStage.ASSIGNED_WITHDRAWALS,
    WorkflowStage.REFERENCE_FACTORS,
    WorkflowStage.LOSSES,
    WorkflowStage.PURCHASE_POINT_ENERGY,
    WorkflowStage.DVC,
    WorkflowStage.CONTROLS,
    WorkflowStage.REPORTS,
)


class PlanStatus(StrEnum):
    """Estado previo de una etapa."""

    READY = "READY"
    CACHED = "CACHED"
    STALE = "STALE"
    BLOCKED = "BLOCKED"


class ExecutionStatus(StrEnum):
    """Estado resultante de una etapa ejecutada."""

    SUCCESS = "SUCCESS"
    SKIPPED = "SKIPPED"
    DRY_RUN = "DRY_RUN"
    FAILED = "FAILED"


class InternalAction(StrEnum):
    """Acciones ejecutadas dentro del proceso principal."""

    PREFLIGHT = "preflight"
    CONTROLS = "controls"
    REPORT_INVENTORY = "report_inventory"


@dataclass(frozen=True, slots=True)
class CommandSpec:
    """Comando concreto que forma parte de una etapa."""

    command_id: str
    argv: tuple[str, ...]
    description: str

    def to_dict(self) -> dict[str, object]:
        return {
            "command_id": self.command_id,
            "argv": list(self.argv),
            "description": self.description,
        }


@dataclass(frozen=True, slots=True)
class StageDefinition:
    """Definición ejecutable de una etapa del flujo."""

    stage: WorkflowStage
    title: str
    description: str
    commands: tuple[CommandSpec, ...]
    inputs: tuple[Path, ...]
    outputs: tuple[Path, ...]
    signature_inputs: tuple[Path, ...]
    internal_action: InternalAction | None = None
    cacheable: bool = True


@dataclass(frozen=True, slots=True)
class StagePlan:
    """Evaluación previa de una etapa."""

    stage: WorkflowStage
    title: str
    status: PlanStatus
    reason: str
    missing_inputs: tuple[str, ...]
    existing_outputs: tuple[str, ...]
    cache_signature: str | None

    def to_dict(self) -> dict[str, object]:
        return {
            "stage": self.stage.value,
            "title": self.title,
            "status": self.status.value,
            "reason": self.reason,
            "missing_inputs": list(self.missing_inputs),
            "existing_outputs": list(self.existing_outputs),
            "cache_signature": self.cache_signature,
        }


@dataclass(frozen=True, slots=True)
class StageExecution:
    """Resultado medible de una etapa."""

    stage: WorkflowStage
    title: str
    status: ExecutionStatus
    started_at_utc: str
    finished_at_utc: str
    duration_seconds: float
    return_code: int | None
    message: str
    outputs: tuple[str, ...]

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["stage"] = self.stage.value
        payload["status"] = self.status.value
        payload["outputs"] = list(self.outputs)
        return payload


ExitCode = Literal[0, 2, 3, 4, 5, 130]


EXIT_SUCCESS: ExitCode = 0
EXIT_PREFLIGHT_FAILED: ExitCode = 2
EXIT_EXECUTION_FAILED: ExitCode = 3
EXIT_OUTPUT_CONFLICT: ExitCode = 4
EXIT_CONTROLS_FAILED: ExitCode = 5
EXIT_INTERRUPTED: ExitCode = 130


__all__ = [
    "EXIT_CONTROLS_FAILED",
    "EXIT_EXECUTION_FAILED",
    "EXIT_INTERRUPTED",
    "EXIT_OUTPUT_CONFLICT",
    "EXIT_PREFLIGHT_FAILED",
    "EXIT_SUCCESS",
    "WORKFLOW_ORDER",
    "CommandSpec",
    "ExecutionStatus",
    "ExitCode",
    "InternalAction",
    "PlanStatus",
    "StageDefinition",
    "StageExecution",
    "StagePlan",
    "WorkflowStage",
]
