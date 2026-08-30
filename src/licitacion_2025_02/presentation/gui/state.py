"""Estado observable y reductores puros de la GUI."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any

from .routes import GuiRoute


class OperationPhase(StrEnum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    CANCELLING = "CANCELLING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class IncidentSeverity(StrEnum):
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


@dataclass(frozen=True, slots=True)
class StageState:
    key: str
    label: str
    status: str = "PENDING"
    progress: float = 0.0
    detail: str = ""


@dataclass(frozen=True, slots=True)
class IncidentState:
    code: str
    severity: IncidentSeverity
    message: str
    stage: str = ""
    action: str = ""
    evidence_path: str = ""


@dataclass(frozen=True, slots=True)
class GuiState:
    route: GuiRoute = GuiRoute.HOME
    dark_mode: bool = False
    page_width: int = 1366
    contract_id: str = "licitacion_2025_02"
    period: str = "2026-06"
    end_period: str = "2026-06"
    force_recalculation: bool = False
    resume_range: bool = False
    selected_run_id: str = ""
    operation: str = ""
    operation_phase: OperationPhase = OperationPhase.IDLE
    operation_message: str = "Listo para operar"
    progress: float = 0.0
    stages: tuple[StageState, ...] = ()
    logs: tuple[str, ...] = ()
    incidents: tuple[IncidentState, ...] = ()
    input_inventory: Mapping[str, Any] = field(default_factory=dict)
    input_items: tuple[Mapping[str, Any], ...] = ()
    contracts: tuple[Mapping[str, Any], ...] = ()
    runs: tuple[Mapping[str, Any], ...] = ()
    selected_run: Mapping[str, Any] = field(default_factory=dict)
    results: Mapping[str, Any] = field(default_factory=dict)
    cne_rows: tuple[Mapping[str, Any], ...] = ()
    diagnostics: Mapping[str, Any] = field(default_factory=dict)
    publications: Mapping[str, Any] = field(default_factory=dict)
    last_result: Mapping[str, Any] = field(default_factory=dict)
    next_action: str = "Ejecutar preflight"
    table_page: int = 0
    table_page_size: int = 25
    filter_text: str = ""
    initialized: bool = False

    @property
    def busy(self) -> bool:
        return self.operation_phase in {OperationPhase.RUNNING, OperationPhase.CANCELLING}


def append_log(state: GuiState, line: str, *, limit: int = 500) -> GuiState:
    cleaned = line.strip()
    if not cleaned:
        return state
    return replace(state, logs=(*state.logs, cleaned)[-limit:])


def apply_event(state: GuiState, event: Mapping[str, Any]) -> GuiState:
    kind = str(event.get("kind") or event.get("type") or "LOG").upper()
    message = str(event.get("message") or event.get("detail") or "").strip()
    progress_value = event.get("progress")
    progress = state.progress
    if isinstance(progress_value, (int, float)):
        progress = min(1.0, max(0.0, float(progress_value)))

    if kind in {"STARTED", "OPERATION_STARTED"}:
        return replace(
            append_log(state, message or "Operación iniciada"),
            operation_phase=OperationPhase.RUNNING,
            operation_message=message or "Operación en curso",
            progress=progress,
        )
    if kind in {"COMPLETED", "OPERATION_COMPLETED", "SUCCESS"}:
        return replace(
            append_log(state, message or "Operación completada"),
            operation_phase=OperationPhase.COMPLETED,
            operation_message=message or "Operación completada",
            progress=1.0,
        )
    if kind in {"FAILED", "ERROR", "INCIDENT"}:
        severity = (
            IncidentSeverity.ERROR if kind != "INCIDENT" else _severity(event.get("severity"))
        )
        incident = IncidentState(
            code=str(event.get("code") or "GUI-OP-001"),
            severity=severity,
            message=message or "La operación informó una incidencia.",
            stage=str(event.get("stage") or ""),
            action=str(
                event.get("recommended_action") or event.get("action") or "Revisar el diagnóstico."
            ),
            evidence_path=str(event.get("evidence_path") or ""),
        )
        return replace(
            append_log(state, incident.message),
            operation_phase=OperationPhase.FAILED
            if severity is IncidentSeverity.ERROR
            else state.operation_phase,
            operation_message=incident.message,
            incidents=(*state.incidents, incident)[-50:],
            progress=progress,
        )
    if kind in {"STAGE", "STAGE_UPDATED", "PROGRESS"}:
        key = str(event.get("stage") or event.get("key") or "operation")
        label = str(event.get("label") or key.replace("_", " ").title())
        status = str(event.get("status") or "RUNNING").upper()
        stages = _upsert_stage(
            state.stages,
            StageState(key=key, label=label, status=status, progress=progress, detail=message),
        )
        return replace(
            append_log(state, message),
            stages=stages,
            operation_message=message or state.operation_message,
            progress=progress,
        )
    return append_log(state, message)


def _severity(value: object) -> IncidentSeverity:
    try:
        return IncidentSeverity(str(value or "WARNING").upper())
    except ValueError:
        return IncidentSeverity.WARNING


def _upsert_stage(stages: tuple[StageState, ...], candidate: StageState) -> tuple[StageState, ...]:
    output = list(stages)
    for index, item in enumerate(output):
        if item.key == candidate.key:
            output[index] = candidate
            return tuple(output)
    output.append(candidate)
    return tuple(output)
