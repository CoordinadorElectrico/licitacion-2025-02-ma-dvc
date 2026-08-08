"""Invariantes arquitectónicas de la exportación de compatibilidad."""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.architecture

ROOT = Path(__file__).resolve().parents[2]


def test_run_export_does_not_invoke_legacy_calculation_or_steps() -> None:
    source = (
        ROOT / "src" / "licitacion_2025_02" / "application" / "run_legacy_export.py"
    ).read_text(encoding="utf-8")

    assert "licitacion_2025_02.legacy" not in source
    assert "licitacion_2025_02.steps" not in source
    assert "recalculates_economic_results: Literal[False] = False" in source
    assert "validate_sealed_run" in source
    assert "verify_legacy_export" in source


def test_legacy_price_alias_is_documented_as_pci() -> None:
    source = (
        ROOT / "src" / "licitacion_2025_02" / "application" / "run_legacy_export.py"
    ).read_text(encoding="utf-8")

    assert "precio_contrato_usd_mwh" in source
    assert "pci_usd_mwh" in source
    assert "precio_energia_indexado_usd_mwh" in source
