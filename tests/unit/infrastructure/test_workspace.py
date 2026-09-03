"""Pruebas del workspace operacional externo."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.domain.errors import WorkspaceError
from licitacion_2025_02.infrastructure.workspace import (
    WORKSPACE_ENV,
    WorkspaceLayout,
    assert_workspace_separated,
    default_workspace_root,
    resolve_workspace,
)


def test_windows_default_uses_local_app_data_and_accepts_accents(tmp_path: Path) -> None:
    root = default_workspace_root(
        environment={"LOCALAPPDATA": str(tmp_path / "Operación á")},
        home=tmp_path,
        os_name="nt",
    )
    assert root == (tmp_path / "Operación á" / "MA-DVC").resolve()
    assert "CoordinadorElectrico" not in str(root)


def test_environment_override_is_canonical(tmp_path: Path) -> None:
    expected = tmp_path / "Workspace técnico"
    layout = resolve_workspace(environment={WORKSPACE_ENV: str(expected)})
    assert layout.root == expected.resolve()
    assert layout.runs == expected.resolve() / "runs"
    assert layout.packages == expected.resolve() / "packages"


def test_workspace_prepare_checks_atomic_write(tmp_path: Path) -> None:
    layout = WorkspaceLayout.from_root(tmp_path / "Operación con acentos").prepare()
    assert layout.runs.is_dir()
    assert layout.packages.is_dir()
    assert not (layout.root / ".workspace-atomic-probe").exists()


def test_default_workspace_cannot_live_inside_repository(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    layout = WorkspaceLayout.from_root(repo / "runs-productivos")
    with pytest.raises(WorkspaceError, match="WORKSPACE_INVALID"):
        assert_workspace_separated(repo, layout)
