"""Pruebas del informe de configuración integral."""

from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.application.configuration_validation import (
    validate_project_configuration,
)

ROOT = Path(__file__).resolve().parents[3]


def test_configuration_validation_reports_expected_warning_only() -> None:
    report = validate_project_configuration(ROOT)

    assert report.status == "WARNING"
    assert report.passed is True
    assert not [check for check in report.checks if check.status == "FAIL"]
    assert report.summary["price_base_usd_mwh"] == "98.699"
    assert report.summary["pmme_usd_mwh"] == "86.072"
    assert report.summary["latest_calculable_price_period"] == "202609"
