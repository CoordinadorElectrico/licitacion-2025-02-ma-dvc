"""Integración del calendario de abril de 2026 con hora operacional 25."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.domain.calendar import calendar_metrics_from_rows, from_components

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


def test_april_2026_preserves_hour_25_without_inventing_civil_timestamp() -> None:
    project = load_project_configuration(ROOT)
    rows: list[dict[str, object]] = []
    hour_25_rows: list[dict[str, object]] = []

    for day_number in range(1, 31):
        current = date(2026, 4, day_number)
        exception = project.calendar.exception_for_date(current)
        hours = exception.expected_operational_hours if exception else tuple(range(1, 25))
        for hour in hours:
            for quarter in range(1, 5):
                row = from_components(current, hour, quarter).to_output_fields()
                rows.append(row)
                if hour == 25:
                    hour_25_rows.append(row)

    metrics = calendar_metrics_from_rows(
        rows,
        scope_name="202604",
        expected_profile=project.expected_calendar_profile("2026-04"),
    )

    assert metrics["unique_operational_hours"] == 721
    assert metrics["unique_operational_15min_intervals"] == 2884
    assert metrics["day_hour_distribution"] == {"24": 29, "25": 1}
    assert metrics["has_25h_day"] is True
    assert metrics["validation_issues"] == []
    assert len(hour_25_rows) == 4
    assert {row["intervalo_operacional"] for row in hour_25_rows} == {
        "20260404_25_1",
        "20260404_25_2",
        "20260404_25_3",
        "20260404_25_4",
    }
    assert all(row["timestamp_referencia"] == "" for row in hour_25_rows)
    assert all(row["timestamp_referencia_ambigua"] is True for row in hour_25_rows)
