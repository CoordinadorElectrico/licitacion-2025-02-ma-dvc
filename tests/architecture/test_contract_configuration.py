"""Invariantes de arquitectura de la configuración contractual tipada."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PRODUCTIVE_FILES = (
    ROOT / "src/licitacion_2025_02/steps/extraer_cmg_barras.py",
    ROOT / "src/licitacion_2025_02/steps/calcular_mai_15min.py",
    ROOT / "src/licitacion_2025_02/steps/generar_reporte_ma_excel.py",
    ROOT / "src/licitacion_2025_02/steps/generar_reporte_dvc_excel.py",
)


def test_critical_contract_values_are_not_hardcoded_in_productive_files() -> None:
    forbidden = ("86.072", "146.3324", "146.3224")

    for path in PRODUCTIVE_FILES:
        content = path.read_text(encoding="utf-8")
        for value in forbidden:
            assert value not in content, f"{value} continúa hardcodeado en {path}"


def test_offer_points_are_not_hardcoded_in_productive_logic() -> None:
    forbidden = ("ALTO JAHUEL 220", "CHARRUA 220", 'barra == "A.JAHUEL"')

    for path in PRODUCTIVE_FILES:
        content = path.read_text(encoding="utf-8")
        for value in forbidden:
            assert value not in content, f"Punto de oferta hardcodeado en {path}: {value}"


def test_monthly_modulation_is_not_a_productive_input() -> None:
    config = json.loads((ROOT / "config/dvc_report_excel.json").read_text(encoding="utf-8"))
    script = (ROOT / "src/licitacion_2025_02/steps/generar_reporte_dvc_excel.py").read_text(
        encoding="utf-8"
    )

    assert "inputs_monthly_dir" not in config["paths"]
    assert "modulacion_monthly_subdir" not in config["input"]
    assert "modulation_registry_path" in config["references"]
    assert "modulacion_monthly_subdir" not in script


def test_contract_is_single_source_for_cmg_targets() -> None:
    config = json.loads((ROOT / "config/cmg_extract.json").read_text(encoding="utf-8"))

    assert "targets" not in config
    assert config["paths"]["contract_config_path"].endswith("licitacion_2025_02.toml")


def test_legacy_calendar_json_is_removed() -> None:
    assert not (ROOT / "config/calendario_operacional.json").exists()
    assert (ROOT / "config/calendar/exceptions.toml").exists()
