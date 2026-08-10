"""Pruebas del calendario operacional compartido."""

from __future__ import annotations

from datetime import date

import pytest

from licitacion_2025_02.domain.calendar import (
    assign_hora_mes_operacional,
    build_intervalo_operacional,
    build_timestamp_reference,
    calendar_metrics_from_qh,
    calendar_metrics_from_rows,
    calendar_validation_row,
    expected_profile_for_period,
    from_components,
    from_row,
    parse_operational_date,
    raise_if_critical,
)
from licitacion_2025_02.domain.errors import CalendarError, CalendarValidationError


def _day_rows(day: str, hours: range) -> list[dict[str, object]]:
    return [
        {
            "fecha_operacional": day,
            "hora_operacional": hour,
            "cuarto_hora": quarter,
            "intervalo_operacional": build_intervalo_operacional(day, hour, quarter),
        }
        for hour in hours
        for quarter in range(1, 5)
    ]


def test_hour_25_has_distinct_key_and_ambiguous_timestamp() -> None:
    assert build_intervalo_operacional("2026-04-04", 25, 1) == "20260404_25_1"
    assert build_intervalo_operacional("2026-04-05", 1, 1) == "20260405_01_1"
    assert build_timestamp_reference("2026-04-04", 25, 1) == ("", True)
    assert build_timestamp_reference("2026-04-05", 1, 2) == (
        "2026-04-05T00:15",
        False,
    )


def test_interval_from_row_and_hora_mes_assignment() -> None:
    intervals = [
        from_row({"fecha": "2026-01-01", "hora": 2, "cuarto_hora": 1}),
        from_components("2026-01-01", 1, 1),
    ]
    assigned = assign_hora_mes_operacional(intervals)
    assert [item.hora_mes_operacional for item in assigned] == [2, 1]
    assert assigned[0].to_output_fields()["intervalo_operacional"] == "20260101_02_1"


def test_calendar_metrics_support_standard_and_25h_days() -> None:
    rows = _day_rows("2026-04-04", range(1, 26)) + _day_rows("2026-04-05", range(1, 25))
    metrics = calendar_metrics_from_rows(
        rows,
        scope_name="test",
        expected_profile={
            "expected_operational_hours": 49,
            "expected_15min_intervals_per_zone": 196,
        },
    )
    assert metrics["unique_operational_hours"] == 49
    assert metrics["unique_operational_15min_intervals"] == 196
    assert metrics["day_hour_distribution"] == {"24": 1, "25": 1}
    assert metrics["has_25h_day"] is True
    assert metrics["validation_issues"] == []


def test_missing_quarter_produces_error_and_validation_row() -> None:
    rows = _day_rows("2026-01-01", range(1, 2))[:-1]
    metrics = calendar_metrics_from_rows(rows, scope_name="missing", expected_profile=None)
    assert metrics["missing_quarter_count"] == 1
    assert metrics["validation_issues"][0]["code"] == "MISSING_QUARTERS"
    row = calendar_validation_row(metrics)
    assert row["validation_status"] == "ERROR"
    with pytest.raises(CalendarValidationError, match="Faltan cuartos"):
        raise_if_critical(metrics["validation_issues"])


def test_qh_metrics_reuse_the_same_engine() -> None:
    month_index = {
        qh: {
            "fecha_operacional": "2026-01-01",
            "hora_operacional": ((qh - 1) // 4) + 1,
            "cuarto_hora": ((qh - 1) % 4) + 1,
            "intervalo_operacional": build_intervalo_operacional(
                "2026-01-01", ((qh - 1) // 4) + 1, ((qh - 1) % 4) + 1
            ),
        }
        for qh in range(1, 9)
    }
    metrics = calendar_metrics_from_qh(
        set(month_index),
        month_index=month_index,
        scope_name="qh",
        expected_profile={
            "expected_operational_hours": 2,
            "expected_15min_intervals_per_zone": 8,
        },
    )
    assert metrics["unique_operational_hours"] == 2
    assert metrics["validation_issues"] == []


def test_expected_profile_supports_both_config_locations() -> None:
    profile = {"expected_operational_hours": 720}
    assert (
        expected_profile_for_period(
            {"expected_month_profiles": {"202606": profile}},
            "2606",
        )
        == profile
    )
    assert (
        expected_profile_for_period(
            {"calendar_model": {"expected_month_profiles": {"202606": profile}}},
            "2026-06",
        )
        == profile
    )
    assert expected_profile_for_period({}, "2026-06") is None


def test_invalid_calendar_values_are_rejected() -> None:
    assert parse_operational_date("20260101") == date(2026, 1, 1)
    with pytest.raises(CalendarError):
        from_components("2026-01-01", 26, 1)
    with pytest.raises(CalendarError):
        from_components("2026-01-01", 1, 5)


def test_operational_interval_identity_helpers_are_stable() -> None:
    from licitacion_2025_02.domain.calendar import (
        build_hora_mes_operacional_map,
        operational_sort_key,
    )

    interval = from_components("2026-01-02", 3, 2)
    earlier = from_components("2026-01-01", 24, 4)
    updated = interval.with_hora_mes_operacional(27)

    assert interval.hour_key == ("2026-01-02", 3)
    assert interval.interval_key == ("2026-01-02", 3, 2)
    assert updated.hora_mes_operacional == 27
    assert operational_sort_key(interval) == interval.interval_key
    assert build_hora_mes_operacional_map((interval, earlier)) == {
        ("2026-01-01", 24): 1,
        ("2026-01-02", 3): 2,
    }
