"""Pruebas de resolución de la raíz y rutas del proyecto."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.domain.errors import ExecutionError
from licitacion_2025_02.infrastructure.paths import (
    ProjectPaths,
    ensure_directory,
    ensure_parent,
    execution_reference_root,
    find_project_root,
    relative_to_root,
    resolve_path,
)


def test_find_project_root_from_nested_file(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    (root / "src" / "pkg").mkdir(parents=True)
    (root / "pyproject.toml").write_text("[project]\nname='x'\n", encoding="utf-8")
    script = root / "src" / "pkg" / "script.py"
    script.write_text("", encoding="utf-8")
    assert find_project_root(script) == root.resolve()
    paths = ProjectPaths(root.resolve())
    assert paths.config == root.resolve() / "config"
    assert paths.reports == root.resolve() / "reports"


def test_path_helpers(tmp_path: Path) -> None:
    root = tmp_path / "repo"
    root.mkdir()
    relative = resolve_path(root, "data/file.csv")
    assert relative == (root / "data" / "file.csv").resolve()
    assert ensure_parent(relative) == relative
    directory = ensure_directory(root / "nested")
    assert directory.is_dir()
    assert relative_to_root(relative, root) == "data/file.csv"


def test_missing_project_root_is_explicit(tmp_path: Path) -> None:
    with pytest.raises(ExecutionError, match="pyproject"):
        find_project_root(tmp_path)


def test_execution_reference_root_supports_external_run_workspace(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    run = tmp_path / "runs" / "contract" / "202606" / "run-id"
    config_dir = run / "inputs" / "effective" / "config" / "workflow"
    processed_dir = run / "intermediate" / "data" / "processed"

    assert execution_reference_root(repo, repo / "config", repo / "data") == repo.resolve()
    assert execution_reference_root(repo, config_dir, processed_dir) == run.resolve()
