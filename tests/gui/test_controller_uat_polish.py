"""Regresión del feedback y refresco automático del controlador GUI."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

import pytest

from licitacion_2025_02.presentation.gui.controller import GuiController
from licitacion_2025_02.presentation.gui.facade_bridge import (
    FacadeBridge,
    GuiOperation,
)
from licitacion_2025_02.presentation.gui.state import OperationPhase

pytestmark = pytest.mark.gui


@dataclass(frozen=True, slots=True)
class PlanRequest:
    period: str


class WarningFacade:
    def plan(self, request: PlanRequest) -> dict[str, object]:
        assert request.period == "2026-07"
        return {
            "status": "WARNING",
            "passed": True,
            "preflight_checks": [
                {
                    "check_id": "cpi.supply_coverage",
                    "status": "WARNING",
                    "message": "CPI futuro aún no disponible.",
                }
            ],
        }


def test_preflight_warning_is_approved_not_failed() -> None:
    async def scenario() -> None:
        controller = GuiController(FacadeBridge(WarningFacade()))
        result = await controller.perform(
            GuiOperation.PLAN,
            {"period": "2026-07"},
        )
        assert result["status"] == "WARNING"
        assert controller.state.operation_phase is OperationPhase.WARNING
        assert controller.state.operation_message == ("Preflight aprobado con advertencias.")
        assert controller.state.next_action == "Ejecutar período"

    asyncio.run(scenario())
