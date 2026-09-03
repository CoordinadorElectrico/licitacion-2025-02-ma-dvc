"""Apertura real de artefactos desde la GUI Windows."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from licitacion_2025_02.presentation.gui.desktop_actions import (
    DesktopTargetUnavailable,
    extract_target_path,
    open_desktop_path,
)

pytestmark = pytest.mark.gui


def test_extract_target_path_from_nested_result(tmp_path: Path) -> None:
    report = tmp_path / "report.xlsx"
    report.write_bytes(b"x")
    result = {"artifact": {"official_report": str(report)}}
    assert extract_target_path(result) == report


def test_open_desktop_path_invokes_startfile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    report = tmp_path / "report.xlsx"
    report.write_bytes(b"x")
    opened: list[str] = []
    monkeypatch.setattr(
        os,
        "startfile",
        lambda value: opened.append(str(value)),
        raising=False,
    )
    assert open_desktop_path(report) == report.resolve()
    assert opened == [str(report.resolve())]


def test_open_desktop_path_rejects_missing_target(tmp_path: Path) -> None:
    with pytest.raises(DesktopTargetUnavailable, match="No existe"):
        open_desktop_path(tmp_path / "missing.xlsx")
