"""Regresiones UAT de warnings, etapas y estados terminales."""

from __future__ import annotations

import pytest

from licitacion_2025_02.presentation.gui.state import (
    GuiState,
    OperationPhase,
    StageState,
    append_log,
    apply_event,
)

pytestmark = pytest.mark.gui


def test_stage_started_completes_only_previous_running_stage() -> None:
    state = GuiState(
        stages=(
            StageState("ma", "MA", "RUNNING", 0.1),
            StageState("retiros", "Retiros", "PENDING", 0.0),
        )
    )
    updated = apply_event(
        state,
        {
            "kind": "stage_started",
            "stage": "retiros",
            "message": "Retiros en ejecución",
            "progress": 0.25,
        },
    )
    assert updated.stages[0].status == "PASS"
    assert updated.stages[1].status == "RUNNING"
    assert updated.progress == 0.25


def test_skipped_control_is_presented_as_deferred() -> None:
    state = apply_event(
        GuiState(),
        {
            "kind": "stage_pending",
            "stage": "controles",
            "message": "Se ejecuta después del sellado.",
            "details": {"status": "SKIPPED"},
        },
    )
    assert state.stages[0].status == "DEFERRED"


def test_warning_is_not_promoted_to_failure() -> None:
    state = apply_event(
        GuiState(),
        {
            "kind": "incident",
            "severity": "warning",
            "message": "CPI futuro aún no disponible.",
        },
    )
    assert state.operation_phase is OperationPhase.WARNING
    assert state.incidents[0].severity.value == "WARNING"


def test_operational_log_deduplicates_consecutive_messages() -> None:
    state = append_log(GuiState(), "Etapa completada")
    state = append_log(state, "  Etapa   completada  ")
    assert state.logs == ("Etapa completada",)
