from __future__ import annotations

import asyncio
from dataclasses import dataclass

import pytest

from licitacion_2025_02.presentation.gui.facade_bridge import (
    FacadeBridge,
    FacadeOperationUnavailable,
    GuiOperation,
    normalize_result,
)


@dataclass(frozen=True)
class Request:
    period: str


class FakeFacade:
    def contracts_list(self) -> list[dict[str, str]]:
        return [{"contract_id": "licitacion_2025_02"}]

    def run(self, request: Request) -> dict[str, str]:
        return {"period": request.period, "status": "COMPLETED"}


class Dumpable:
    def model_dump(self, *, mode: str) -> dict[str, str]:
        assert mode == "json"
        return {"status": "PASS"}


def test_bridge_invokes_sync_methods_without_blocking_contract() -> None:
    bridge = FacadeBridge(FakeFacade())
    contracts = asyncio.run(bridge.invoke(GuiOperation.CONTRACTS_LIST))
    result = asyncio.run(bridge.invoke(GuiOperation.RUN, {"period": "2026-06"}))
    assert contracts["items"][0]["contract_id"] == "licitacion_2025_02"
    assert result["status"] == "COMPLETED"


def test_bridge_reports_missing_operations_and_normalizes_models() -> None:
    bridge = FacadeBridge(FakeFacade())
    with pytest.raises(FacadeOperationUnavailable):
        asyncio.run(bridge.invoke(GuiOperation.DOCTOR))
    assert normalize_result(Dumpable()) == {"status": "PASS"}
