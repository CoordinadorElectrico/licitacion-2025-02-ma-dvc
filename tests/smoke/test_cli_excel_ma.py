"""Smoke test del comando opcional de control Excel MA."""

from __future__ import annotations

from rich.text import Text
from typer.testing import CliRunner

from licitacion_2025_02.cli import app

runner = CliRunner()


def test_excel_ma_help() -> None:
    result = runner.invoke(app, ["validate", "excel-ma", "--help"])

    assert result.exit_code == 0
    output = Text.from_ansi(result.stdout).plain
    assert "Período" in output
    assert "tolerance" in output
    assert "mai-dir" in output
