"""Smoke tests de los comandos de ingreso de insumos."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from typer.testing import CliRunner

import licitacion_2025_02.cli as cli_module
from licitacion_2025_02.cli import app

runner = CliRunner()


class FakeFacade:
    contract_id = "licitacion_2025_02"

    def __init__(self, *_args: object, **_kwargs: object) -> None:
        pass

    def input_inventory(self, request: object) -> object:
        return SimpleNamespace(
            status="PASS",
            period="202607",
            root="C:/Operacion/MA-DVC",
            ready=True,
            next_action="Ejecutar preflight",
            missing=(),
            items=(
                SimpleNamespace(
                    exists=True,
                    label="Costo marginal quinceminutal",
                    destination="data/raw/202607/cmg/cmg2607_15min_formateado.csv",
                    sha256="a" * 64,
                ),
            ),
            to_dict=lambda: {
                "status": "PASS",
                "period": "202607",
                "ready": True,
                "items": [],
            },
        )

    def sync_inputs(self, request: object) -> dict[str, object]:
        return {
            "status": "PASS",
            "source_root": "C:/Fuente",
            "destination_root": "C:/Operacion/MA-DVC",
            "start_period": "202601",
            "end_period": "202607",
            "imported": [{"key": "cmg_15min"}],
            "reused": [],
            "missing": [],
        }

    def import_input(self, request: object) -> object:
        inventory = self.input_inventory(request)
        return SimpleNamespace(
            key="cmg_15min",
            destination="C:/Operacion/MA-DVC/data/raw/202607/cmg/input.csv",
            mode="COPY",
            sha256="b" * 64,
            inventory=inventory,
            to_dict=lambda: {"status": "PASS", "key": "cmg_15min"},
        )


@pytest.mark.smoke
def test_inputs_list_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli_module, "AppFacade", FakeFacade)
    result = runner.invoke(app, ["inputs", "list", "2026-07", "--json"])
    assert result.exit_code == 0
    assert '"period": "202607"' in result.stdout


@pytest.mark.smoke
def test_inputs_import_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "cmg.csv"
    source.write_text("a;b\n", encoding="utf-8")
    monkeypatch.setattr(cli_module, "AppFacade", FakeFacade)
    result = runner.invoke(
        app,
        [
            "inputs",
            "import",
            "2026-07",
            "--key",
            "cmg_15min",
            "--source",
            str(source),
            "--json",
        ],
    )
    assert result.exit_code == 0
    assert '"key": "cmg_15min"' in result.stdout


@pytest.mark.smoke
def test_inputs_sync_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source_root = tmp_path / "source"
    source_root.mkdir()
    monkeypatch.setattr(cli_module, "AppFacade", FakeFacade)
    result = runner.invoke(
        app,
        [
            "inputs",
            "sync",
            str(source_root),
            "2026-01",
            "2026-07",
            "--json",
        ],
    )
    assert result.exit_code == 0
    assert '"end_period": "202607"' in result.stdout
