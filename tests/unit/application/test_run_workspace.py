"""Pruebas del workspace aislado y de sus snapshots por contenido."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from licitacion_2025_02.application.monthly_workflow import MonthlyWorkflowBuilder
from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.application.run_workspace import (
    RunWorkspaceBuilder,
    combined_file_set_hash,
)
from licitacion_2025_02.domain.runs import FileRole, RunFileRecord, SnapshotMode
from licitacion_2025_02.infrastructure.run_repository import RunRepository

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def short_repo_root() -> Iterator[Path]:
    """Usa una raíz temporal corta para no depender de MAX_PATH en Windows."""

    with TemporaryDirectory(prefix="m9-") as directory:
        yield Path(directory) / "r"


def _copy_minimal_project(destination: Path) -> None:
    destination.mkdir()
    for directory in ("config", "inputs", "templates", "src"):
        shutil.copytree(ROOT / directory, destination / directory)
    for filename in (
        "pyproject.toml",
        "requirements.txt",
        "MANIFEST.in",
        ".python-version",
    ):
        shutil.copy2(ROOT / filename, destination / filename)


def test_combined_file_set_hash_is_order_independent() -> None:
    first = RunFileRecord(
        role=FileRole.INPUT,
        logical_path="inputs/a.csv",
        stored_path="inputs/a.csv",
        size_bytes=1,
        sha256="a" * 64,
        snapshot_mode=SnapshotMode.CONTENT_STORE,
    )
    second = RunFileRecord(
        role=FileRole.INPUT,
        logical_path="inputs/b.csv",
        stored_path="inputs/b.csv",
        size_bytes=2,
        sha256="b" * 64,
        snapshot_mode=SnapshotMode.CONTENT_STORE,
    )

    assert combined_file_set_hash((first, second)) == combined_file_set_hash((second, first))


def test_workspace_snapshots_inputs_and_redirects_all_outputs(
    short_repo_root: Path,
) -> None:
    repo_root = short_repo_root
    _copy_minimal_project(repo_root)
    project = load_project_configuration(repo_root)
    source_builder = MonthlyWorkflowBuilder(project, "2026-06")
    for path in source_builder.paths.external_inputs:
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("placeholder\n", encoding="utf-8", newline="\n")

    repository = RunRepository(repo_root, repo_root / "runs")
    workspace = RunWorkspaceBuilder(project, "2026-06", repository).prepare("test-run")

    assert workspace.run_paths.run_dir.is_dir()
    assert workspace.effective_builder.paths.raw_cmg.is_file()
    assert workspace.effective_builder.paths.raw_cmg.is_relative_to(workspace.run_paths.snapshots)
    assert workspace.effective_builder.paths.ma_workbook.is_relative_to(workspace.run_paths.outputs)
    assert workspace.effective_builder.paths.withdrawals.is_relative_to(
        workspace.run_paths.intermediate
    )
    assert workspace.configuration_set_sha256 != "0" * 64
    assert workspace.effective_configuration_set_sha256 != "0" * 64
    assert workspace.template_sha256 != "0" * 64
    assert any(record.role == FileRole.SOURCE for record in workspace.file_records)
    assert any(
        record.logical_path == "repository/config/performance/contractual_cne_v1.toml"
        for record in workspace.file_records
    )
    assert all(
        record.stored_path is not None
        for record in workspace.file_records
        if record.snapshot_mode == SnapshotMode.CONTENT_STORE
    )
