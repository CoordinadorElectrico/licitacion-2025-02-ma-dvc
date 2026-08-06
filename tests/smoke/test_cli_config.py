"""Pruebas smoke del comando de validación contractual."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from licitacion_2025_02.cli import app

ROOT = Path(__file__).resolve().parents[2]
runner = CliRunner()


@pytest.mark.smoke
@pytest.mark.configuration
def test_config_check_json() -> None:
    result = runner.invoke(app, ["config", "check", "--root", str(ROOT), "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["status"] == "WARNING"
    assert payload["contract_id"] == "licitacion_2025_02"
    assert not [check for check in payload["checks"] if check["status"] == "FAIL"]


@pytest.mark.smoke
@pytest.mark.configuration
def test_config_check_human_output() -> None:
    result = runner.invoke(app, ["config", "check", "--root", str(ROOT)])

    assert result.exit_code == 0
    assert "Configuración WARNING" in result.stdout
    assert "contract.ma_thresholds" in result.stdout
