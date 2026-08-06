"""Smoke test del comando opcional de control Excel MA."""

from __future__ import annotations

from typer.testing import CliRunner

from licitacion_2025_02.cli import app

runner = CliRunner()


def test_excel_ma_help() -> None:
    result = runner.invoke(app, ["validate", "excel-ma", "--help"])

    assert result.exit_code == 0
    assert "Período" in result.stdout
    assert "tolerance" in result.stdout
    assert "mai-dir" in result.stdout
