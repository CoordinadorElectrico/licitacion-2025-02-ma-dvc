from __future__ import annotations

from licitacion_2025_02.presentation.gui.controller import (
    _human_next_action,
    _preferred_run,
    _run_period,
)
from licitacion_2025_02.presentation.gui.state import GuiState
from licitacion_2025_02.presentation.gui.views import (
    _diagnostic_detail,
    _display_period,
    _preferred_result_payload,
)


def _run() -> dict[str, object]:
    return {
        "period": "202607",
        "run_id": "run-july",
        "aliases": ["latest", "current", "published"],
        "calculation_status": "COMPLETED",
        "next_action": "completed",
        "dvc_total_usd": "-1369130.4831261095",
    }


def test_dashboard_period_and_lifecycle_are_derived_from_current_run() -> None:
    run = _run()
    preferred = _preferred_run((run,))
    assert preferred["run_id"] == "run-july"
    assert _run_period(preferred) == "2026-07"
    assert _display_period(preferred, "2026-06") == "2026-07"
    assert _human_next_action("completed") == "Proceso completado"


def test_results_button_uses_current_run_real_period_and_run_id() -> None:
    state = GuiState(period="2026-06", runs=(_run(),))
    assert _preferred_result_payload(state) == {
        "period": "2026-07",
        "selector": "run-july",
    }


def test_cpi_warning_explains_operational_horizon() -> None:
    detail = _diagnostic_detail(
        {
            "check_id": "cpi.supply_coverage",
            "status": "WARNING",
            "message": "La serie CPI aún no cubre todos los meses futuros del suministro.",
            "details": {
                "latest_calculable_period": "202609",
                "first_unavailable_period": "202610",
            },
        },
        "2026-07",
    )
    assert "Puede ejecutar hasta 2026-09 inclusive" in detail
    assert "Desde 2026-10" in detail
    assert "2026-07: habilitado" in detail
    assert "no es un FAIL" in detail


def test_gui_bootstraps_runtime_encoding() -> None:
    from licitacion_2025_02.presentation.gui import app as gui_app

    assert gui_app._GUI_RUNTIME_ENCODING is not None
