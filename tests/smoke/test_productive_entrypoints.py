"""Smoke tests de los entry points productivos históricos durante la migración."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from licitacion_2025_02.infrastructure.runtime_encoding import (
    decode_utf8_strict,
    utf8_child_environment,
)

PRODUCTIVE_ENTRYPOINTS = (
    "src/licitacion_2025_02/pipelines/procesar_cmg_pipeline.py",
    "src/licitacion_2025_02/steps/extraer_cmg_barras.py",
    "src/licitacion_2025_02/steps/calcular_mai_15min.py",
    "src/licitacion_2025_02/steps/generar_reporte_ma_excel.py",
    "src/licitacion_2025_02/steps/extraer_retiros_licitacion_15min.py",
    "src/licitacion_2025_02/steps/calcular_factores_asignacion_dx.py",
    "src/licitacion_2025_02/steps/construir_retiros_asignados_15min.py",
    "src/licitacion_2025_02/steps/normalizar_tablas_fr_semestrales.py",
    "src/licitacion_2025_02/steps/extraer_factor_perdidas_mensual.py",
    "src/licitacion_2025_02/steps/construir_energia_punto_compra_15min.py",
    "src/licitacion_2025_02/steps/generar_reporte_dvc_excel.py",
)


@pytest.mark.smoke
@pytest.mark.parametrize("relative_path", PRODUCTIVE_ENTRYPOINTS)
def test_productive_entrypoint_help(relative_path: str) -> None:
    root = Path(__file__).resolve().parents[2]
    environment = os.environ.copy()
    source_path = str(root / "src")
    existing = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = (
        source_path if not existing else f"{source_path}{os.pathsep}{existing}"
    )

    # El comando utiliza únicamente el intérprete actual y rutas internas controladas.
    result = subprocess.run(  # noqa: S603
        [sys.executable, str(root / relative_path), "--help"],
        cwd=root,
        env=utf8_child_environment(environment),
        capture_output=True,
        text=False,
        timeout=30,
        check=False,
    )

    stdout = decode_utf8_strict(
        result.stdout or b"",
        source=f"{relative_path}:stdout",
    )
    stderr = decode_utf8_strict(
        result.stderr or b"",
        source=f"{relative_path}:stderr",
    )

    assert result.returncode == 0, stderr
    assert "usage:" in stdout.lower()
