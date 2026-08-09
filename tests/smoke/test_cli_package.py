"""Smoke tests de la interfaz de paquete oficial."""

from rich.text import Text
from typer.testing import CliRunner

from licitacion_2025_02.cli import app

runner = CliRunner()


def test_package_help_exposes_single_official_package() -> None:
    result = runner.invoke(app, ["package", "--help"])
    assert result.exit_code == 0
    plain = Text.from_ansi(result.stdout).plain
    assert "--run" in plain
    assert "--output-dir" in plain
    assert "--audience" not in plain
    assert "único paquete oficial" in plain
