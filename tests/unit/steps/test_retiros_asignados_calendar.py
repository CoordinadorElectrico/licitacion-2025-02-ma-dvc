"""Regresión del calendario DST en el índice posicional de retiros asignados."""

from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.infrastructure.config import load_calendar_config
from licitacion_2025_02.steps.construir_retiros_asignados_15min import (
    build_month_operational_index,
)

ROOT = Path(__file__).resolve().parents[3]


def test_april_positional_index_preserves_operational_hour_25() -> None:
    _calendar_path, calendar = load_calendar_config(ROOT)
    index = build_month_operational_index(period="202604", calendar_config=calendar)

    assert len(index) == 2884
    assert index[385]["intervalo_operacional"] == "20260404_25_1"
    assert index[385]["hora_operacional"] == 25
    assert index[385]["timestamp_referencia"] == ""
    assert index[389]["intervalo_operacional"] == "20260405_01_1"
    assert index[2884]["hora_mes_operacional"] == 721


def test_september_positional_index_does_not_synthesize_missing_hour() -> None:
    _calendar_path, calendar = load_calendar_config(ROOT)
    index = build_month_operational_index(period="202609", calendar_config=calendar)

    assert len(index) == 2876
    assert index[481]["intervalo_operacional"] == "20260906_02_1"
    assert index[481]["hora_operacional"] == 2
    assert index[2876]["hora_mes_operacional"] == 719
