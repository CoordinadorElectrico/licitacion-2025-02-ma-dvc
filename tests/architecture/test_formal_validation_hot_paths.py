"""Invariantes arquitectónicas de rendimiento del framework de controles."""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.architecture
ROOT = Path(__file__).resolve().parents[2]


def test_canonical_scanner_does_not_use_dict_reader() -> None:
    source = (
        ROOT / "src" / "licitacion_2025_02" / "application" / "validation_scanners.py"
    ).read_text(encoding="utf-8")
    assert "csv.DictReader" not in source
    assert "csv.reader" in source
    assert "sample_every_rows" in source


def test_formal_validation_does_not_import_legacy_code() -> None:
    source = (
        ROOT / "src" / "licitacion_2025_02" / "application" / "formal_validation.py"
    ).read_text(encoding="utf-8")
    assert "licitacion_2025_02.legacy" not in source
    assert "comparar_metodologias" not in source
