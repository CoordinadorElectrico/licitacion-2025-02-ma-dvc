"""Paridad del adaptador Typer con los contratos compartidos de aplicación."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from licitacion_2025_02.application.app_facade import AppFacade
from licitacion_2025_02.application.view_models import ContractSummaryViewModel
from licitacion_2025_02.cli import app

RUNNER = CliRunner()


@pytest.mark.smoke
def test_contracts_json_is_serialized_from_shared_view_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    expected = ContractSummaryViewModel(
        contract_id="contract-test",
        name="Contrato de prueba",
        status="draft",
        supply_start="2026-01-01",
        supply_end="2026-12-31",
        path="config/contracts/contract-test.toml",
    )
    monkeypatch.setattr(AppFacade, "list_contracts", lambda self: (expected,))

    result = RUNNER.invoke(app, ["contracts", "list", "--json"])

    assert result.exit_code == 0
    assert json.loads(result.stdout) == [expected.to_dict()]


@pytest.mark.smoke
def test_cli_keeps_public_command_surface_after_facade_extraction() -> None:
    commands = (
        ["contracts", "list", "--help"],
        ["plan", "--help"],
        ["run", "--help"],
        ["run-range", "--help"],
        ["runs", "list", "--help"],
        ["runs", "show", "--help"],
        ["runs", "use", "--help"],
        ["runs", "open", "--help"],
        ["performance", "assess", "--help"],
        ["finalize", "run", "--help"],
        ["finalize", "range", "--help"],
        ["doctor", "--help"],
        ["workspace", "show", "--help"],
        ["config", "check", "--help"],
    )
    for arguments in commands:
        result = RUNNER.invoke(app, arguments)
        assert result.exit_code == 0, (arguments, result.stdout)
