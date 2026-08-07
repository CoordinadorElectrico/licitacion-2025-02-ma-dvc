"""Invariantes de aislamiento de componentes históricos."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.architecture

ROOT = Path(__file__).resolve().parents[2]
LEGACY_NAMES = (
    "agregar_cmg_a_horario.py",
    "construir_retiros_asignados_1h.py",
    "construir_energia_punto_compra_1h.py",
    "comparar_metodologias_ma_dvc.py",
)


def test_historical_modules_are_outside_productive_packages() -> None:
    legacy_dir = ROOT / "src" / "licitacion_2025_02" / "legacy"
    steps_dir = ROOT / "src" / "licitacion_2025_02" / "steps"
    validation_dir = ROOT / "src" / "licitacion_2025_02" / "validation"

    for name in LEGACY_NAMES[:3]:
        assert (legacy_dir / name).is_file()
        assert not (steps_dir / name).exists()

    assert (legacy_dir / LEGACY_NAMES[3]).is_file()
    assert not (validation_dir / LEGACY_NAMES[3]).exists()


def test_legacy_package_is_excluded_from_distribution() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    excluded = pyproject["tool"]["setuptools"]["packages"]["find"]["exclude"]

    assert "licitacion_2025_02.legacy*" in excluded


def test_productive_pipeline_does_not_expose_legacy_switch() -> None:
    pipeline = (
        ROOT / "src" / "licitacion_2025_02" / "pipelines" / "procesar_cmg_pipeline.py"
    ).read_text(encoding="utf-8")

    assert "include-legacy-1h" not in pipeline
    assert "agregar_cmg_a_horario" not in pipeline


def test_calendar_compatibility_shim_is_removed() -> None:
    assert not (ROOT / "src" / "licitacion_2025_02" / "utils").exists()
