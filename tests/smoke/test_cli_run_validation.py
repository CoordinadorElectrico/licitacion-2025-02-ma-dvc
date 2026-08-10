"""Smoke tests del comando validate run."""

from __future__ import annotations

import pytest
from rich.text import Text
from typer.testing import CliRunner

from licitacion_2025_02.cli import app

pytestmark = pytest.mark.smoke
runner = CliRunner()


def test_validate_run_help_exposes_immutable_identity() -> None:
    result = runner.invoke(app, ["validate", "run", "--help"])
    assert result.exit_code == 0
    output = Text.from_ansi(result.stdout).plain
    assert "--run" in output
    assert "--contract" in output
    assert "--runs-dir" in output
