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
        ["run-range", "--help"],
        ["publish", "--help"],
        ["verify", "--help"],
        ["doctor", "--help"],
        ["workspace", "show", "--help"],
        ["runs", "list", "--help"],
        ["runs", "show", "--help"],
        ["runs", "use", "--help"],
        ["runs", "open", "--help"],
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


@pytest.mark.smoke
def test_run_range_help_exposes_resume_and_batch_options() -> None:
    result = RUNNER.invoke(app, ["run-range", "--help"])

    assert result.exit_code == 0
    output = Text.from_ansi(result.stdout).plain
    for option in (
        "--resume",
        "--batch",
        "--continue-on-error",
        "--snapshot-mode",
        "--runs-dir",
    ):
        assert option in output


@pytest.mark.smoke
def test_runs_commands_expose_aliases_and_artifacts() -> None:
    show = Text.from_ansi(RUNNER.invoke(app, ["runs", "show", "--help"]).stdout).plain
    use = Text.from_ansi(RUNNER.invoke(app, ["runs", "use", "--help"]).stdout).plain
    open_result = RUNNER.invoke(app, ["runs", "open", "--help"])
    opened = Text.from_ansi(open_result.stdout).plain

    assert "latest/current/published" in show
    assert "current" in use
    assert open_result.exit_code == 0
    for artifact in ("technical", "official", "package", "dvc", "cne"):
        assert artifact in opened
