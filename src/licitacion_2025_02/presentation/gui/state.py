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
    WARNING = "WARNING"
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
    preflight: Mapping[str, Any] = field(default_factory=dict)
    application_info: Mapping[str, Any] = field(default_factory=dict)
    last_result: Mapping[str, Any] = field(default_factory=dict)
    next_action: str = "Ejecutar preflight"
    table_page: int = 0
    table_page_size: int = 25
    filter_text: str = ""
    initialized: bool = False

    @property
    def busy(self) -> bool:
        return self.operation_phase in {
            OperationPhase.RUNNING,
            OperationPhase.CANCELLING,
        }


def append_log(state: GuiState, line: str, *, limit: int = 500) -> GuiState:
    cleaned = " ".join(line.strip().split())
    if not cleaned or (state.logs and state.logs[-1] == cleaned):
        return state
    return replace(state, logs=(*state.logs, cleaned)[-limit:])


def apply_event(state: GuiState, event: Mapping[str, Any]) -> GuiState:
    kind = str(event.get("kind") or event.get("type") or "LOG").upper()
    message = str(event.get("message") or event.get("detail") or "").strip()
    severity = str(event.get("severity") or "INFO").upper()
    details_value = event.get("details")
    details = details_value if isinstance(details_value, Mapping) else {}
    progress = _event_progress(event, state.progress)

    if kind in {"STARTED", "OPERATION_STARTED"}:
        return replace(
            append_log(state, message or "Operación iniciada"),
            operation_phase=OperationPhase.RUNNING,
            operation_message=message or "Operación en curso",
            progress=progress,
        )

    if kind in {"STAGE_PLANNED", "STAGE_PENDING"}:
        key = str(event.get("stage") or event.get("key") or "operation")
        stage = StageState(
            key=key,
            label=_stage_label(key, details),
            status=_visual_stage_status(details.get("status") or "PENDING"),
            progress=progress,
            detail=message,
        )
        return replace(state, stages=_upsert_stage(state.stages, stage))

    if kind == "STAGE_STARTED":
        key = str(event.get("stage") or "operation")
        stages = _complete_previous_running(state.stages, next_key=key)
        stage = StageState(
            key=key,
            label=_stage_label(key, details),
            status="RUNNING",
            progress=progress,
            detail=message,
        )
        return replace(
            append_log(state, message or f"Iniciando {stage.label}"),
            stages=_upsert_stage(stages, stage),
            operation_phase=OperationPhase.RUNNING,
            operation_message=message or f"Ejecutando {stage.label}",
            progress=progress,
        )

    if kind == "STAGE_FINISHED":
        key = str(event.get("stage") or "operation")
        status = _stage_status(details.get("status"), severity)
        stage = StageState(
            key=key,
            label=_stage_label(key, details),
            status=status,
            progress=1.0 if status in {"PASS", "DEFERRED", "REUSED"} else progress,
            detail=message,
        )
        next_state = replace(
            append_log(state, message or f"{stage.label}: {status}"),
            stages=_upsert_stage(state.stages, stage),
            operation_message=message or state.operation_message,
            progress=progress,
        )
        if status == "FAIL":
            return _append_incident(
                replace(next_state, operation_phase=OperationPhase.FAILED),
                event,
                message or f"La etapa {stage.label} falló.",
                stage=key,
            )
        return next_state

    if kind in {"FAILED", "ERROR", "INCIDENT"}:
        incident_severity = (
            IncidentSeverity.ERROR if kind != "INCIDENT" else _severity(event.get("severity"))
        )
        incident = IncidentState(
            code=str(event.get("code") or details.get("code") or "GUI-OP-001"),
            severity=incident_severity,
            message=message or "La operación informó una incidencia.",
            stage=str(event.get("stage") or details.get("stage") or ""),
            action=str(
                event.get("recommended_action")
                or event.get("action")
                or details.get("action")
                or "Revisar el diagnóstico."
            ),
            evidence_path=str(event.get("evidence_path") or details.get("evidence_path") or ""),
        )
        phase = state.operation_phase
        if incident_severity is IncidentSeverity.ERROR:
            phase = OperationPhase.FAILED
        elif phase is not OperationPhase.RUNNING:
            phase = OperationPhase.WARNING
        return replace(
            append_log(state, incident.message),
            operation_phase=phase,
            operation_message=incident.message,
            incidents=(*state.incidents, incident)[-50:],
            progress=progress,
        )

    if kind in {
        "COMPLETED",
        "OPERATION_COMPLETED",
        "SUCCESS",
        "OPERATION_FINISHED",
    }:
        exit_code = details.get("exit_code")
        failed = (
            severity == "ERROR"
            or _nonzero_exit_code(exit_code)
            or _status_failed(details.get("status"))
            or _status_failed(details.get("calculation_status"))
        )
        if failed:
            failed_state = replace(
                append_log(state, message or "Operación finalizada con errores"),
                operation_phase=OperationPhase.FAILED,
                operation_message=message or "Operación finalizada con errores",
                progress=progress,
            )
            return _append_incident(
                failed_state,
                event,
                message or "La operación finalizó con errores.",
            )
        return replace(
            append_log(state, message or "Operación completada"),
            operation_phase=OperationPhase.COMPLETED,
            operation_message=message or "Operación completada",
            progress=1.0,
            stages=_close_stages(state.stages),
        )

    if kind in {"STAGE", "STAGE_UPDATED", "PROGRESS"}:
        key = str(event.get("stage") or event.get("key") or "operation")
        status = _stage_status(
            event.get("status") or details.get("status") or "RUNNING",
            severity,
        )
        stages = state.stages
        if status == "RUNNING":
            stages = _complete_previous_running(stages, next_key=key)
        stage = StageState(
            key=key,
            label=str(event.get("label") or details.get("title") or _stage_label(key, details)),
            status=status,
            progress=progress,
            detail=message,
        )
        return replace(
            append_log(state, message),
            stages=_upsert_stage(stages, stage),
            operation_message=message or state.operation_message,
            progress=progress,
        )
    return append_log(state, message)


def _stage_label(key: str, details: Mapping[str, Any]) -> str:
    title = details.get("title")
    if title:
        return str(title)
    labels = {
        "preflight": "Preflight",
        "ma": "MA quinceminutal",
        "retiros": "Retiros regulados",
        "asignacion_dx": "Asignación DX",
        "retiros_asignados": "Retiros asignados",
        "fr": "Factores de referenciación",
        "perdidas": "Pérdidas mensuales",
        "energia_punto_compra": "Energía en punto de compra",
        "modulacion": "Modulación contractual integrada en DVC",
        "dvc": "Valorización DVC",
        "controles": "Validación y elegibilidad posteriores al sellado",
        "reportes": "Reportes técnicos",
    }
    return labels.get(key, key.replace("_", " ").title())


def _event_progress(event: Mapping[str, Any], fallback: float) -> float:
    progress_value = event.get("progress")
    if isinstance(progress_value, (int, float)):
        return min(1.0, max(0.0, float(progress_value)))
    current = event.get("current")
    total = event.get("total")
    if isinstance(current, int) and isinstance(total, int) and total > 0 and 0 <= current <= total:
        return current / total
    return fallback


def _append_incident(
    state: GuiState,
    event: Mapping[str, Any],
    message: str,
    *,
    stage: str = "",
) -> GuiState:
    details_value = event.get("details")
    details = details_value if isinstance(details_value, Mapping) else {}
    incident = IncidentState(
        code=str(event.get("code") or details.get("code") or "GUI-OP-001"),
        severity=IncidentSeverity.ERROR,
        message=message,
        stage=stage or str(event.get("stage") or details.get("stage") or ""),
        action=str(
            event.get("action")
            or details.get("action")
            or "Revise Diagnóstico y el log técnico antes de reintentar."
        ),
        evidence_path=str(event.get("evidence_path") or details.get("evidence_path") or ""),
    )
    return replace(state, incidents=(*state.incidents, incident)[-50:])


def _severity(value: object) -> IncidentSeverity:
    try:
        return IncidentSeverity(str(value or "WARNING").upper())
    except ValueError:
        return IncidentSeverity.WARNING


def _visual_stage_status(value: object) -> str:
    normalized = str(value or "").upper()
    if normalized == "SKIPPED":
        return "DEFERRED"
    return normalized or "PENDING"


def _stage_status(value: object, severity: str) -> str:
    normalized = str(value or "").upper()
    if severity == "ERROR" or normalized in {
        "FAIL",
        "FAILED",
        "ERROR",
        "BLOCKED",
        "INVALID",
    }:
        return "FAIL"
    if normalized in {"PASS", "SUCCESS", "COMPLETED", "VERIFIED"}:
        return "PASS"
    if normalized == "REUSED":
        return "REUSED"
    if normalized in {"SKIPPED", "DEFERRED", "DIFERIDO"}:
        return "DEFERRED"
    if normalized in {"WARNING", "WARN"}:
        return "WARNING"
    return normalized or "RUNNING"


def _status_failed(value: object) -> bool:
    return str(value or "").upper() in {
        "FAIL",
        "FAILED",
        "ERROR",
        "BLOCKED",
        "INVALID",
        "NOT_PUBLICABLE",
    }


def _nonzero_exit_code(value: object) -> bool:
    return isinstance(value, int) and value != 0


def _upsert_stage(
    stages: tuple[StageState, ...],
    candidate: StageState,
) -> tuple[StageState, ...]:
    output = list(stages)
    for index, item in enumerate(output):
        if item.key == candidate.key:
            output[index] = candidate
            return tuple(output)
    output.append(candidate)
    return tuple(output)


def _complete_previous_running(
    stages: tuple[StageState, ...],
    *,
    next_key: str,
) -> tuple[StageState, ...]:
    output: list[StageState] = []
    for stage in stages:
        if stage.key != next_key and stage.status == "RUNNING":
            output.append(
                replace(
                    stage,
                    status="PASS",
                    progress=1.0,
                    detail=stage.detail or "Etapa completada.",
                )
            )
        else:
            output.append(stage)
    return tuple(output)


def _close_stages(stages: tuple[StageState, ...]) -> tuple[StageState, ...]:
    output: list[StageState] = []
    for stage in stages:
        if stage.status == "RUNNING":
            output.append(replace(stage, status="PASS", progress=1.0))
        elif stage.status == "SKIPPED":
            output.append(replace(stage, status="DEFERRED", progress=1.0))
        else:
            output.append(stage)
    return tuple(output)
