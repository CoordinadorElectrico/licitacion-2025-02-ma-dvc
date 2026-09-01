"""Regresiones observadas durante UAT real de julio 2026."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest

from licitacion_2025_02.presentation.gui.controller import GuiController
from licitacion_2025_02.presentation.gui.facade_bridge import FacadeBridge, GuiOperation
from licitacion_2025_02.presentation.gui.state import GuiState, OperationPhase, apply_event

pytestmark = pytest.mark.gui


@dataclass(frozen=True, slots=True)
class Request:
    period: str


class FailedRunFacade:
    def __init__(self) -> None:
        self.sink: Callable[[Any], None] | None = None

    def replace_event_sink(
        self,
        sink: Callable[[Any], None] | None,
    ) -> Callable[[Any], None] | None:
        previous = self.sink
        self.sink = sink
        return previous

    def run(self, request: Request) -> dict[str, object]:
        assert request.period == "2026-07"
        if self.sink is not None:
            self.sink(
                {
                    "kind": "stage_started",
                    "message": "Factores de referenciación",
                    "stage": "reference_factors",
                    "current": 6,
                    "total": 11,
                    "progress": 6 / 11,
                    "details": {"title": "Factores de referenciación"},
                }
            )
            self.sink(
                {
                    "kind": "stage_finished",
                    "severity": "error",
                    "message": "La etapa terminó con error.",
                    "stage": "reference_factors",
                    "details": {"status": "FAIL"},
                }
            )
        return {
            "calculation_status": "FAILED",
            "next_action": "inspect_failure",
            "workflow": {
                "status": "FAIL",
                "exit_code": 3,
                "error": (
                    "Traceback controlado\n[LOSSES_MONTH_MISSING] El workbook no contiene julio."
                ),
            },
        }


def test_bridge_delivers_real_events_and_controller_preserves_failed_result() -> None:
    async def scenario() -> None:
        controller = GuiController(FacadeBridge(FailedRunFacade()))
        result = await controller.perform(GuiOperation.RUN, {"period": "2026-07"})
        assert result["calculation_status"] == "FAILED"
        assert controller.state.operation_phase is OperationPhase.FAILED
        assert controller.state.progress >= 6 / 11
        reference_stage = next(
            stage for stage in controller.state.stages if stage.key == "reference_factors"
        )
        assert reference_stage.status == "FAIL"
        assert any("Factores de referenciación" in line for line in controller.state.logs)
        assert "LOSSES_MONTH_MISSING" in controller.state.operation_message
        assert controller.state.incidents

    asyncio.run(scenario())


def test_operation_finished_error_never_becomes_completed() -> None:
    state = apply_event(
        GuiState(operation_phase=OperationPhase.RUNNING),
        {
            "kind": "operation_finished",
            "severity": "error",
            "message": "Ejecución FAILED.",
            "details": {"exit_code": 3, "status": "FAILED"},
        },
    )
    assert state.operation_phase is OperationPhase.FAILED
    assert state.progress == 0.0
    assert state.incidents
