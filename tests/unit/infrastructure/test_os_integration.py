"""Pruebas de apertura nativa sin PowerShell."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from licitacion_2025_02.infrastructure import os_integration


def test_windows_open_path_supports_accents(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = tmp_path / "Informe técnico á.xlsx"
    target.write_bytes(b"xlsx")
    observed: list[str] = []

    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setitem(vars(os), "startfile", lambda value: observed.append(str(value)))

    os_integration.open_path(target)

    assert observed == [str(target.resolve())]


def test_open_path_requires_existing_target(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        os_integration.open_path(tmp_path / "missing")
