"""Controles arquitectónicos de las fundaciones compartidas."""

from __future__ import annotations

import ast
from pathlib import Path

PRODUCTIVE_FILES = (
    "pipelines/procesar_cmg_pipeline.py",
    "steps/extraer_cmg_barras.py",
    "steps/calcular_mai_15min.py",
    "steps/generar_reporte_ma_excel.py",
    "steps/extraer_retiros_licitacion_15min.py",
    "steps/calcular_factores_asignacion_dx.py",
    "steps/construir_retiros_asignados_15min.py",
    "steps/normalizar_tablas_fr_semestrales.py",
    "steps/extraer_factor_perdidas_mensual.py",
    "steps/construir_energia_punto_compra_15min.py",
    "steps/generar_reporte_dvc_excel.py",
)

FORBIDDEN_LOCAL_HELPERS = {
    "_utc_now_iso",
    "find_project_root",
    "load_json",
    "load_config_json",
    "resolve_path",
    "period_ids",
    "write_csv",
    "parse_float",
    "normalize_header",
    "calendar_issues",
    "load_calendar_config",
    "expected_profile_for_period",
    "raise_if_critical",
}


def _source_root() -> Path:
    return Path(__file__).resolve().parents[2] / "src" / "licitacion_2025_02"


def test_productive_modules_do_not_redefine_shared_foundations() -> None:
    violations: dict[str, list[str]] = {}
    root = _source_root()

    for relative in PRODUCTIVE_FILES:
        path = root / relative
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        definitions = {
            node.name
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        duplicated = sorted(definitions & FORBIDDEN_LOCAL_HELPERS)
        if duplicated:
            violations[relative] = duplicated

    assert violations == {}


def test_calendar_heavy_productive_steps_import_canonical_module() -> None:
    root = _source_root()
    files = (
        "steps/calcular_mai_15min.py",
        "steps/construir_retiros_asignados_15min.py",
        "steps/construir_energia_punto_compra_15min.py",
        "steps/generar_reporte_dvc_excel.py",
    )

    missing: list[str] = []
    for relative in files:
        text = (root / relative).read_text(encoding="utf-8")
        if "from licitacion_2025_02.domain.calendar import" not in text:
            missing.append(relative)

    assert missing == []
