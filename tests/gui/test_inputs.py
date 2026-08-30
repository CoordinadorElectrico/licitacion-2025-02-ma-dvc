"""Contratos GUI de ingreso de insumos."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

import pytest

from licitacion_2025_02.presentation.gui.controller import GuiController
from licitacion_2025_02.presentation.gui.facade_bridge import GuiOperation
from licitacion_2025_02.presentation.gui.routes import GuiRoute


class InputBridge:
    def supports(self, operation: GuiOperation) -> bool:
        return operation in {GuiOperation.INPUTS_LIST, GuiOperation.INPUTS_IMPORT}

    async def invoke(
        self,
        operation: GuiOperation,
        payload: Mapping[str, Any] | None = None,
        *,
        emit: Any = None,
    ) -> Mapping[str, Any]:
        inventory = {
            "status": "PASS",
            "period": "202607",
            "root": "C:/Operacion/MA-DVC",
            "ready": True,
            "next_action": "Ejecutar preflight",
            "items": [{"key": "cmg_15min", "exists": True}],
        }
        if operation is GuiOperation.INPUTS_IMPORT:
            return {"status": "PASS", "inventory": inventory}
        return inventory


@pytest.mark.gui
def test_controller_refreshes_and_imports_inputs() -> None:
    async def scenario() -> None:
        controller = GuiController(InputBridge())  # type: ignore[arg-type]
        await controller.refresh_inputs()
        assert controller.state.route is GuiRoute.INPUTS
        assert controller.state.input_items[0]["key"] == "cmg_15min"
        await controller.perform(
            GuiOperation.INPUTS_IMPORT,
            {"period": "2026-07", "key": "cmg_15min", "source": "C:/cmg.csv"},
        )
        assert controller.state.input_inventory["ready"] is True
        assert controller.state.next_action == "Ejecutar preflight"

    asyncio.run(scenario())
