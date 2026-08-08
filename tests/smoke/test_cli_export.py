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
    assert "--run" in result.stdout
    assert "--in-place" in result.stdout
    assert "v0.3" in result.stdout


def test_export_rejects_unknown_schema() -> None:
    result = runner.invoke(app, ["export", "2026-06", "--schema", "v9"])

    assert result.exit_code != 0
    assert "Solo se admite" in result.output


def test_export_requires_run_or_explicit_in_place_mode() -> None:
    result = runner.invoke(app, ["export", "2026-06", "--schema", "v0.3"])

    assert result.exit_code != 0
    assert "exige --run" in result.output
