from __future__ import annotations

import asyncio
import inspect
from dataclasses import dataclass, field

import pytest

from licitacion_2025_02.presentation.gui.controller import GuiController
from licitacion_2025_02.presentation.gui.facade_bridge import (
    FacadeBridge,
    GuiOperation,
)
from licitacion_2025_02.presentation.gui.routes import GuiRoute
from licitacion_2025_02.presentation.gui.state import GuiState
from licitacion_2025_02.presentation.gui.theme_runtime import apply_visual_mode
from licitacion_2025_02.presentation.gui.views import (
    _execute,
    _preflight_checks,
    _preflight_decision,
)

pytestmark = pytest.mark.gui


@dataclass
class FakeControl:
    bgcolor: str | None = None
    color: str | None = None
    controls: list[FakeControl] = field(default_factory=list)


@dataclass(frozen=True)
class SelectionRequest:
    period: str
    selector: str


class SelectionFacade:
    def show_run(self, request: SelectionRequest) -> dict[str, str]:
        return {
            "run_id": request.selector,
            "period": request.period,
            "calculation_status": "COMPLETED",
        }


def test_dark_mode_maps_exact_design_system_tokens() -> None:
    expected = {
        "#0B1F33": "#F8FAFC",
        "#006D77": "#5EEAD4",
        "#C5F2F2": "#134E4A",
        "#FFF1C2": "#713F12",
        "#BA1A1A": "#FCA5A5",
        "#FFDAD6": "#7F1D1D",
        "#146C43": "#86EFAC",
        "#C8F4D8": "#14532D",
        "#EFF3F8": "#111827",
        "#15202B": "#F8FAFC",
        "#52606D": "#CBD5E1",
        "#C2CBD6": "#475569",
    }
    controls = [FakeControl(color=source) for source in expected]
    root = FakeControl(bgcolor="#F7F9FC", controls=controls)

    apply_visual_mode(root, dark=True)

    assert root.bgcolor == "#0B1220"
    assert [item.color for item in controls] == list(expected.values())


def test_preflight_distinguishes_not_run_warning_and_blocked() -> None:
    pending = GuiState(period="2026-07", end_period="2026-07")
    assert _preflight_decision(pending) == (False, False, False, "2026-07")

    warning = GuiState(
        period="2026-07",
        end_period="2026-07",
        preflight={
            "_gui_executed": True,
            "_gui_period": "202607",
            "_gui_end_period": "202607",
            "_gui_contract_id": "licitacion_2025_02",
            "status": "PASS",
            "preflight_checks": [
                {
                    "check_id": "workflow.inputs",
                    "status": "PASS",
                    "message": "Inputs disponibles.",
                }
            ],
            "configuration": {
                "status": "WARNING",
                "checks": [
                    {
                        "check_id": "cpi.supply_coverage",
                        "status": "WARNING",
                        "message": "La serie CPI no cubre meses futuros.",
                    }
                ],
            },
        },
    )
    assert _preflight_decision(warning) == (True, False, True, "2026-07")
    assert any(
        item.get("check_id") == "cpi.supply_coverage"
        for item in _preflight_checks(warning.preflight)
    )

    blocked = GuiState(
        period="2026-07",
        end_period="2026-07",
        preflight={
            **warning.preflight,
            "preflight_checks": [
                {
                    "check_id": "workflow.inputs",
                    "status": "FAIL",
                    "message": "Falta un input.",
                }
            ],
        },
    )
    assert _preflight_decision(blocked) == (True, True, True, "2026-07")


def test_execution_period_fields_do_not_rebuild_on_each_keystroke() -> None:
    source = inspect.getsource(_execute)

    assert "on_change=lambda event: cb.set_period" not in source
    assert "on_change=lambda event: cb.set_end_period" not in source
    assert 'remember("period", event)' in source
    assert 'remember("end_period", event)' in source


def test_bridge_maps_legacy_run_id_to_selector_request() -> None:
    async def scenario() -> None:
        bridge = FacadeBridge(SelectionFacade())
        result = await bridge.invoke(
            GuiOperation.RUNS_SHOW,
            {"period": "2026-07", "run_id": "current"},
        )
        assert result["run_id"] == "current"

    asyncio.run(scenario())


def test_results_route_refreshes_without_unhandled_request_error() -> None:
    async def scenario() -> None:
        controller = GuiController(FacadeBridge(SelectionFacade()))
        controller.set_execution_fields(period="2026-07", end_period="2026-07")
        controller.select_run("current")
        controller.navigate(GuiRoute.RESULTS)
        await asyncio.sleep(0)
        await asyncio.sleep(0.05)
        assert controller.state.selected_run["run_id"] == "current"
        assert not controller.state.incidents

    asyncio.run(scenario())
