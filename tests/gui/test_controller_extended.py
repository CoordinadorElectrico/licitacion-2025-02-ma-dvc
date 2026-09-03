from __future__ import annotations

import asyncio
from collections.abc import Mapping
from contextlib import suppress
from typing import Any

from licitacion_2025_02.presentation.gui.controller import GuiController
from licitacion_2025_02.presentation.gui.facade_bridge import GuiOperation
from licitacion_2025_02.presentation.gui.routes import GuiRoute
from licitacion_2025_02.presentation.gui.state import OperationPhase


class Bridge:
    def supports(self, operation: GuiOperation) -> bool:
        return operation is not GuiOperation.WORKSPACE_SHOW

    async def invoke(
        self,
        operation: GuiOperation,
        payload: Mapping[str, Any] | None = None,
        *,
        emit: Any = None,
    ) -> Mapping[str, Any]:
        if operation is GuiOperation.CONTRACTS_LIST:
            return {"items": [{"contract_id": "licitacion_2025_02"}]}
        if operation is GuiOperation.RUNS_LIST:
            return {"items": []}
        if operation is GuiOperation.DOCTOR:
            return {"status": "PASS"}
        if operation is GuiOperation.CONFIG_CHECK:
            return {"status": "PASS"}
        if operation is GuiOperation.FINALIZE_RUN:
            return {"status": "VERIFIED", "next_action": "Abrir package"}
        raise ValueError("fallo controlado")


def test_initialize_diagnostics_cancel_and_finalize_paths() -> None:
    async def scenario() -> None:
        controller = GuiController(Bridge())  # type: ignore[arg-type]
        states = []
        unsubscribe = controller.subscribe(states.append)
        await controller.initialize()
        assert controller.state.initialized
        assert controller.state.contracts
        await controller.load_diagnostics()
        assert controller.state.route is GuiRoute.DIAGNOSTICS
        result = await controller.perform(GuiOperation.FINALIZE_RUN, {})
        assert result["status"] == "VERIFIED"
        assert controller.state.publications["status"] == "VERIFIED"
        controller.request_cancel()
        assert controller.state.operation_phase is OperationPhase.COMPLETED
        controller.toggle_theme()
        assert controller.state.dark_mode
        unsubscribe()
        assert states

    asyncio.run(scenario())


def test_controller_records_failure_as_actionable_incident() -> None:
    async def scenario() -> None:
        controller = GuiController(Bridge())  # type: ignore[arg-type]
        with suppress(ValueError):
            await controller.perform(GuiOperation.RUN, {})
        assert controller.state.operation_phase is OperationPhase.FAILED
        assert controller.state.incidents[-1].code == "GUI-OP-001"

    asyncio.run(scenario())
