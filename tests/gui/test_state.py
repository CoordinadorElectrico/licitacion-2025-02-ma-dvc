from __future__ import annotations

from licitacion_2025_02.presentation.gui.state import (
    GuiState,
    IncidentSeverity,
    OperationPhase,
    append_log,
    apply_event,
)


def test_event_reducer_tracks_progress_stages_and_completion() -> None:
    state = apply_event(GuiState(), {"kind": "STARTED", "message": "Inicio", "progress": 0.1})
    assert state.operation_phase is OperationPhase.RUNNING
    state = apply_event(
        state, {"kind": "STAGE", "stage": "ma", "label": "MA", "status": "RUNNING", "progress": 0.4}
    )
    assert state.stages[0].key == "ma"
    state = apply_event(state, {"kind": "COMPLETED", "message": "Listo"})
    assert state.operation_phase is OperationPhase.COMPLETED
    assert state.progress == 1.0


def test_event_reducer_records_actionable_incident_and_bounds_logs() -> None:
    state = apply_event(
        GuiState(),
        {
            "kind": "INCIDENT",
            "severity": "ERROR",
            "code": "X",
            "message": "Fallo",
            "action": "Corregir",
        },
    )
    assert state.incidents[-1].severity is IncidentSeverity.ERROR
    assert state.incidents[-1].action == "Corregir"
    for index in range(510):
        state = append_log(state, str(index))
    assert len(state.logs) == 500
    assert state.logs[-1] == "509"
