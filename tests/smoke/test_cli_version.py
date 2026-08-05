"""Pruebas rápidas del empaquetado y del comando de versión."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from licitacion_2025_02._version import __version__, __version_label__
from licitacion_2025_02.cli import APPLICATION_TITLE, app

runner = CliRunner()


@pytest.mark.smoke
def test_version_command() -> None:
    result = runner.invoke(app, ["version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == f"ma-dvc {__version_label__}"


@pytest.mark.smoke
def test_root_version_option() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == f"ma-dvc {__version_label__}"


@pytest.mark.smoke
def test_version_json_output() -> None:
    result = runner.invoke(app, ["version", "--json"])

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["application"] == "ma-dvc"
    assert payload["version"] == __version_label__
    assert payload["package_version"] == __version__


@pytest.mark.smoke
def test_version_verbose_output() -> None:
    result = runner.invoke(app, ["version", "--verbose"])

    assert result.exit_code == 0
    assert APPLICATION_TITLE in result.stdout
    assert "Versión de paquete" in result.stdout
    assert __version__ in result.stdout


@pytest.mark.smoke
def test_verbose_and_json_are_mutually_exclusive() -> None:
    result = runner.invoke(app, ["version", "--json", "--verbose"])

    assert result.exit_code != 0
    assert "no pueden utilizarse simultáneamente" in result.output
