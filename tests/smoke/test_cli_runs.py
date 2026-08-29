"""Pruebas smoke de la interfaz de corridas inmutables."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from rich.text import Text
from typer.testing import CliRunner

from licitacion_2025_02.cli import app

ROOT = Path(__file__).resolve().parents[2]
RUNNER = CliRunner()


@pytest.mark.smoke
@pytest.mark.parametrize(
    "arguments",
    [
        ["run", "--help"],
        ["publish", "--help"],
        ["verify", "--help"],
        ["doctor", "--help"],
        ["workspace", "show", "--help"],
        ["runs", "list", "--help"],
        ["runs", "show", "--help"],
        ["performance", "assess", "--help"],
        ["finalize", "run", "--help"],
        ["finalize", "range", "--help"],
    ],
)
def test_phase9_commands_expose_help(arguments: list[str]) -> None:
    result = RUNNER.invoke(app, arguments)

    assert result.exit_code == 0


@pytest.mark.smoke
def test_run_help_exposes_immutability_and_lineage_options() -> None:
    result = RUNNER.invoke(app, ["run", "--help"])

    assert result.exit_code == 0
    output = Text.from_ansi(result.stdout).plain
    for option in (
        "--parent-run",
        "--snapshot-mode",
        "--allow-dirty",
        "--runs-dir",
        "--in-place",
    ):
        assert option in output


@pytest.mark.smoke
def test_runs_list_empty_period_as_json(tmp_path: Path) -> None:
    result = RUNNER.invoke(
        app,
        [
            "runs",
            "list",
            "2026-06",
            "--root",
            str(ROOT),
            "--runs-dir",
            str(tmp_path / "runs"),
            "--json",
        ],
    )

    assert result.exit_code == 0
    assert json.loads(result.stdout) == []


@pytest.mark.smoke
def test_workspace_show_json_uses_external_root(tmp_path: Path) -> None:
    result = RUNNER.invoke(
        app,
        ["workspace", "show", "--path", str(tmp_path / "Operación á"), "--json"],
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["root"] == (tmp_path / "Operación á").resolve().as_posix()
    assert payload["runs"].endswith("/runs")
