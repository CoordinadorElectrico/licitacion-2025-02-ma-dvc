"""Prueba smoke del comando de exportación de compatibilidad."""

from __future__ import annotations

import pytest
from typer.testing import CliRunner

from licitacion_2025_02.cli import app

pytestmark = [pytest.mark.artifact, pytest.mark.smoke]

runner = CliRunner()


def test_export_help() -> None:
    result = runner.invoke(app, ["export", "--help"])

    assert result.exit_code == 0
    assert "--schema" in result.stdout
    assert "v0.3" in result.stdout


def test_export_rejects_unknown_schema() -> None:
    result = runner.invoke(app, ["export", "2026-06", "--schema", "v9"])

    assert result.exit_code != 0
    assert "Solo se admite" in result.output
