"""Pruebas de persistencia atómica de workbooks."""

from __future__ import annotations

from pathlib import Path

import pytest

from licitacion_2025_02.infrastructure.workbook_io import save_workbook_atomic

pytestmark = pytest.mark.unit


class FakeWorkbook:
    """Workbook mínimo para comprobar reemplazo atómico."""

    def __init__(self, payload: bytes) -> None:
        self.payload = payload

    def save(self, filename: str) -> None:
        Path(filename).write_bytes(self.payload)


def test_save_workbook_atomic_replaces_destination(tmp_path: Path) -> None:
    destination = tmp_path / "report.xlsx"
    destination.write_bytes(b"old")

    save_workbook_atomic(FakeWorkbook(b"new"), destination)

    assert destination.read_bytes() == b"new"
    assert not list(tmp_path.glob(".*.tmp.xlsx"))
