from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

import pytest

from licitacion_2025_02.presentation.gui.controller import GuiController, OperationAlreadyRunning
from licitacion_2025_02.presentation.gui.facade_bridge import GuiOperation
from licitacion_2025_02.presentation.gui.routes import GuiRoute
from licitacion_2025_02.presentation.gui.state import OperationPhase


class FakeBridge:
    def __init__(self) -> None:
        self.release = asyncio.Event()

    def supports(self, operation: GuiOperation) -> bool:
        return True

    async def invoke(
        self, operation: GuiOperation, payload: Mapping[str, Any] | None = None, *, emit: Any = None
    ) -> Mapping[str, Any]:
        if emit:
            emit({"kind": "STAGE", "stage": "preflight", "progress": 0.5, "message": "Validando"})
        if operation is GuiOperation.RUN:
            await self.release.wait()
        if operation is GuiOperation.RUNS_LIST:
            return {"items": [{"run_id": "run-1", "status": "COMPLETED"}]}
        if operation is GuiOperation.RUNS_SHOW:
            return {"run_id": "run-1", "cne_rows": [{"dvc_total_usd": "1"}]}
        return {"status": "PASS"}


def test_controller_enforces_one_productive_operation() -> None:
    async def scenario() -> None:
        bridge = FakeBridge()
        controller = GuiController(bridge)  # type: ignore[arg-type]
        task = asyncio.create_task(controller.perform(GuiOperation.RUN, {"period": "2026-06"}))
        await asyncio.sleep(0)
        with pytest.raises(OperationAlreadyRunning):
            await controller.perform(GuiOperation.RUN, {"period": "2026-07"})
        bridge.release.set()
        await task
        assert controller.state.operation_phase is OperationPhase.COMPLETED
        assert controller.state.stages[0].key == "preflight"

    asyncio.run(scenario())


def test_controller_loads_runs_and_contractual_results() -> None:
    async def scenario() -> None:
        bridge = FakeBridge()
        bridge.release.set()
        controller = GuiController(bridge)  # type: ignore[arg-type]
        await controller.load_runs()
        assert controller.state.runs[0]["run_id"] == "run-1"
        controller.select_run("run-1")
        await controller.load_selected_run()
        assert controller.state.route is GuiRoute.RESULTS
        assert controller.state.cne_rows[0]["dvc_total_usd"] == "1"

    asyncio.run(scenario())


def test_controller_updates_recalculation_and_resume_options() -> None:
    controller = GuiController(FakeBridge())  # type: ignore[arg-type]
    controller.set_execution_fields(force_recalculation=True, resume_range=True)
    assert controller.state.force_recalculation is True
    assert controller.state.resume_range is True
