from __future__ import annotations

import asyncio
import inspect
from pathlib import Path

import pytest

from licitacion_2025_02.application.app_facade import AppFacade
from licitacion_2025_02.presentation.gui.controller import GuiController
from licitacion_2025_02.presentation.gui.facade_bridge import FacadeBridge
from licitacion_2025_02.presentation.gui.views import _diagnostics, _runs

pytestmark = pytest.mark.gui


class DiagnosticFacade:
    def __init__(self) -> None:
        self.prepare_values: list[bool] = []

    def doctor(self, period: str = "", contract_id: str = "") -> dict[str, object]:
        del period, contract_id
        return {"status": "PASS", "checks": []}

    def configuration(self, contract_id: str = "") -> dict[str, object]:
        del contract_id
        return {"status": "PASS", "checks": []}

    def workspace(self, *, prepare: bool = False) -> dict[str, object]:
        self.prepare_values.append(prepare)
        return {
            "root": "C:/workspace",
            "runs": "C:/workspace/runs",
            "packages": "C:/workspace/packages",
            "logs": "C:/workspace/logs",
            "exports": "C:/workspace/exports",
            "environment_variable": "MA_DVC_WORKSPACE",
            "prepared": prepare,
        }


def test_runs_period_is_committed_only_when_catalog_is_refreshed() -> None:
    source = inspect.getsource(_runs)

    assert "on_change=lambda event: cb.set_period" not in source
    assert "on_change=remember_period" in source
    assert "selected_period = _normalized_period(draft_period)" in source
    assert '"period": selected_period' in source


def test_runs_toolbar_has_no_expanded_child_inside_wrapped_row() -> None:
    source = inspect.getsource(_runs)

    assert "wrap=True" in source
    assert "ft.Container(expand=True)" not in source


def test_diagnostics_uses_a_supported_workspace_icon_token() -> None:
    source = inspect.getsource(_diagnostics)

    assert '"FOLDER_MANAGED"' not in source
    assert '"FOLDER_OPEN"' in source


def test_workspace_view_reports_real_directory_state(tmp_path: Path) -> None:
    root = tmp_path / "MA-DVC"

    unresolved = AppFacade.workspace_view(root)
    assert unresolved.prepared is False

    prepared = AppFacade.workspace_view(root, prepare=True)
    assert prepared.prepared is True
    assert Path(prepared.root).is_dir()
    assert Path(prepared.runs).is_dir()
    assert Path(prepared.packages).is_dir()
    assert Path(prepared.logs).is_dir()
    assert Path(prepared.exports).is_dir()

    observed = AppFacade.workspace_view(root)
    assert observed.prepared is True


def test_diagnostics_requests_workspace_preparation() -> None:
    async def scenario() -> None:
        facade = DiagnosticFacade()
        controller = GuiController(FacadeBridge(facade))

        await controller.load_diagnostics()

        assert facade.prepare_values == [True]
        assert controller.state.diagnostics["workspace"]["prepared"] is True

    asyncio.run(scenario())
