from __future__ import annotations

from dataclasses import replace

import flet as ft

from licitacion_2025_02.presentation.gui.facade_bridge import GuiOperation
from licitacion_2025_02.presentation.gui.routes import GuiRoute
from licitacion_2025_02.presentation.gui.state import GuiState, StageState
from licitacion_2025_02.presentation.gui.views import ViewCallbacks, build_content


def _callbacks() -> ViewCallbacks:
    return ViewCallbacks(
        navigate=lambda route: None,
        execute=lambda operation, payload: None,
        cancel=lambda: None,
        set_contract=lambda value: None,
        set_period=lambda value: None,
        set_end_period=lambda value: None,
        set_force_recalculation=lambda value: None,
        set_resume_range=lambda value: None,
        select_run=lambda value: None,
        set_filter=lambda value: None,
        set_table_page=lambda value: None,
        pick_input=lambda item: None,
        refresh_inputs=lambda: None,
    )


def test_every_route_builds_headlessly() -> None:
    state = GuiState(
        runs=({"run_id": "run-1", "period": "202606", "status": "COMPLETED"},),
        selected_run={"dvc_total_usd": "100"},
        results={
            "dvc_total_usd": "100",
            "energia_equivalente_mwh": "200",
            "precio_indexado_usd_mwh": "99.1",
        },
        cne_rows=({"concesionaria": "DX", "dvc_total_usd": "100"},),
        stages=(StageState("ma", "MA", "PASS", 1.0),),
        diagnostics={"doctor": {"status": "PASS"}},
    )
    for route in GuiRoute:
        control = build_content(ft, replace(state, route=route), _callbacks())
        assert control is not None


def test_execute_callback_contract_accepts_gui_operation() -> None:
    observed: list[GuiOperation] = []
    callbacks = _callbacks()
    callbacks = replace(callbacks, execute=lambda operation, payload: observed.append(operation))
    control = build_content(ft, replace(GuiState(), route=GuiRoute.EXECUTE), callbacks)
    assert control is not None
    assert observed == []


def test_execution_options_are_reflected_in_state() -> None:
    state = GuiState(
        force_recalculation=True, resume_range=True, period="2026-01", end_period="2026-07"
    )
    control = build_content(ft, replace(state, route=GuiRoute.EXECUTE), _callbacks())
    assert control is not None
