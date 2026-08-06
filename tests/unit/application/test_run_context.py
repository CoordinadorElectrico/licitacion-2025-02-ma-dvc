"""Pruebas del contexto mínimo de ejecución."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from pytest import MonkeyPatch

from licitacion_2025_02.application.run_context import RunContext, build_run_id


def test_run_id_and_context_are_reproducible(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    instant = datetime(2026, 8, 5, 12, 30, tzinfo=UTC)
    assert build_run_id("2026-06", instant=instant, revision="abc123") == (
        "202606-20260805T123000Z-abc123"
    )
    monkeypatch.setenv("USERNAME", "alvaro")
    context = RunContext.create(
        "2606",
        project_root=tmp_path,
        application_version="0.4.0-dev",
        git_revision="abc123",
        instant=instant,
    )
    assert context.period == "202606"
    assert context.operator == "alvaro"
    assert context.run_id.endswith("-abc123")
    assert context.to_dict()["project_root"] == tmp_path.resolve().as_posix()
