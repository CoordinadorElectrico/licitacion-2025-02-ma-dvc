"""Pruebas de la raíz operacional portable."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from licitacion_2025_02.infrastructure.operational_root import (
    is_portable_root,
    prepare_operational_root,
)


@pytest.mark.unit
def test_source_mode_preserves_original_root(tmp_path: Path) -> None:
    assert is_portable_root(tmp_path) is False
    assert prepare_operational_root(tmp_path, workspace_root=tmp_path / "workspace") == tmp_path


@pytest.mark.unit
def test_portable_mode_materializes_versioned_writable_runtime(tmp_path: Path) -> None:
    product = tmp_path / "portable"
    workspace = tmp_path / "workspace"
    (product / "config/contracts").mkdir(parents=True)
    (product / "src/licitacion_2025_02").mkdir(parents=True)
    (product / "inputs/reference").mkdir(parents=True)
    (product / "MA-DVC.portable.json").write_text("{}\n", encoding="utf-8")
    (product / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    (product / "config/contracts/licitacion_2025_02.toml").write_text(
        "contract_id='licitacion_2025_02'\n", encoding="utf-8"
    )
    (product / "src/licitacion_2025_02/example.py").write_text("VALUE = 1\n", encoding="utf-8")
    (product / "inputs/reference/reference.csv").write_text("a;b\n", encoding="utf-8")

    runtime = prepare_operational_root(product, workspace_root=workspace, version="0.5.0")

    assert runtime == (workspace / "runtime/0.5.0").resolve()
    assert (runtime / "pyproject.toml").is_file()
    assert (runtime / "config/contracts/licitacion_2025_02.toml").is_file()
    assert (runtime / "src/licitacion_2025_02/example.py").is_file()
    assert (runtime / "inputs/reference/reference.csv").is_file()
    marker = json.loads((runtime / ".ma-dvc-runtime.json").read_text(encoding="utf-8"))
    assert marker["version"] == "0.5.0"
    assert marker["product_root"] == product.resolve().as_posix()
