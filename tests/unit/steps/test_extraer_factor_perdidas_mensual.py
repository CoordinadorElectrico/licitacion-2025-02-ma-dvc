"""Regresiones del step mensual de factores de pérdidas."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from licitacion_2025_02.domain.period import period_ids_full
from licitacion_2025_02.steps import extraer_factor_perdidas_mensual as perdidas


class _StopAfterPeriodResolution(RuntimeError):
    """Corta la prueba después de resolver y desempaquetar el período."""


@pytest.mark.parametrize(
    ("cli_args", "period_value"),
    [
        (["--periodo", "2026-06"], "2026-06"),
        (["--periodo", "202606"], "202606"),
        (["--yymm", "2606"], "2606"),
    ],
)
def test_loss_step_uses_complete_period_identity(
    monkeypatch: pytest.MonkeyPatch,
    cli_args: list[str],
    period_value: str,
) -> None:
    """El step debe resolver YYYYMM, YYMM, año y mes para los tres formatos CLI."""

    expected = ("202606", "2606", 2026, 6)
    assert period_ids_full(period_value) == expected

    observed: list[str] = []

    def fake_period_ids(value: str) -> tuple[str, str, int, int]:
        observed.append(value)
        return expected

    def stop_after_period_resolution(_start: Path) -> Path:
        raise _StopAfterPeriodResolution

    monkeypatch.setattr(perdidas, "period_ids", fake_period_ids)
    monkeypatch.setattr(perdidas, "find_project_root", stop_after_period_resolution)
    monkeypatch.setattr(
        sys,
        "argv",
        ["extraer_factor_perdidas_mensual.py", *cli_args],
    )

    with pytest.raises(_StopAfterPeriodResolution):
        perdidas.main()

    assert observed == [period_value]
