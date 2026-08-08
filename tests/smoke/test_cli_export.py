"""Prueba smoke del comando de exportación de compatibilidad."""

from __future__ import annotations

import pytest
from rich.text import Text
from typer.testing import CliRunner

from licitacion_2025_02.cli import app

pytestmark = [pytest.mark.artifact, pytest.mark.smoke]

runner = CliRunner()


def test_export_help() -> None:
    result = runner.invoke(app, ["export", "--help"])

    assert result.exit_code == 0
    output = Text.from_ansi(result.stdout).plain
    assert "--schema" in output
    assert "--run" in output
    assert "--in-place" in output
    assert "v0.3" in output


def test_export_rejects_unknown_schema() -> None:
    result = runner.invoke(app, ["export", "2026-06", "--schema", "v9"])

    assert result.exit_code != 0
    assert "Solo se admite" in Text.from_ansi(result.output).plain


def test_export_requires_run_or_explicit_in_place_mode() -> None:
    result = runner.invoke(app, ["export", "2026-06", "--schema", "v0.3"])

    assert result.exit_code != 0
    assert "exige --run" in Text.from_ansi(result.output).plain
