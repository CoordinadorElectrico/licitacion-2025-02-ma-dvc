"""Integración del calendario para un mes operacional estándar."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import cast

import pytest

from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.domain.calendar import calendar_metrics_from_rows, from_components

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


def _month_rows(year: int, month: int) -> list[dict[str, object]]:
    project = load_project_configuration(ROOT)
    rows: list[dict[str, object]] = []
    day = date(year, month, 1)
    expected_profile = project.expected_calendar_profile(f"{year:04d}-{month:02d}")
    expected_day_count = cast(int, expected_profile["expected_day_count"])
    for day_number in range(1, expected_day_count + 1):
        current = day.replace(day=day_number)
        exception = project.calendar.exception_for_date(current)
        hours = exception.expected_operational_hours if exception else tuple(range(1, 25))
        for hour in hours:
            for quarter in range(1, project.calendar.intervals_per_hour + 1):
                rows.append(from_components(current, hour, quarter).to_output_fields())
    return rows


def test_june_2026_has_720_hours_and_2880_intervals() -> None:
    project = load_project_configuration(ROOT)
    expected = project.expected_calendar_profile("2026-06")

    metrics = calendar_metrics_from_rows(
        _month_rows(2026, 6),
        scope_name="202606",
        expected_profile=expected,
    )

    assert metrics["unique_operational_hours"] == 720
    assert metrics["unique_operational_15min_intervals"] == 2880
    assert metrics["day_hour_distribution"] == {"24": 30}
    assert metrics["validation_issues"] == []
