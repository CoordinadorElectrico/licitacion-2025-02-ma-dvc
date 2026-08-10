"""Invariantes de retiro de componentes históricos del producto actual."""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.architecture

ROOT = Path(__file__).resolve().parents[2]
HISTORICAL_NAMES = (
    "agregar_cmg_a_horario.py",
    "construir_retiros_asignados_1h.py",
    "construir_energia_punto_compra_1h.py",
    "comparar_metodologias_ma_dvc.py",
)


def test_historical_modules_are_absent_from_current_tree() -> None:
    source_root = ROOT / "src" / "licitacion_2025_02"

    assert not (source_root / "legacy").exists()
    for name in HISTORICAL_NAMES:
        assert list(source_root.rglob(name)) == []


def test_productive_pipeline_does_not_expose_historical_switch() -> None:
    pipeline = (
        ROOT / "src" / "licitacion_2025_02" / "pipelines" / "procesar_cmg_pipeline.py"
    ).read_text(encoding="utf-8")

    assert "include-legacy-1h" not in pipeline
    assert "agregar_cmg_a_horario" not in pipeline


def test_current_source_does_not_import_legacy_namespace() -> None:
    source_root = ROOT / "src" / "licitacion_2025_02"
    for path in source_root.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "licitacion_2025_02.legacy" not in source


def test_calendar_compatibility_shim_is_removed() -> None:
    assert not (ROOT / "src" / "licitacion_2025_02" / "utils").exists()
