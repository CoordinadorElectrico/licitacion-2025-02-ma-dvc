"""Pruebas de la configuración tipada del calendario operacional."""

from __future__ import annotations

from pathlib import Path
from typing import cast

from licitacion_2025_02.infrastructure.project_config import (
    load_operational_calendar_config,
)

ROOT = Path(__file__).resolve().parents[3]
CALENDAR_PATH = ROOT / "config" / "calendar" / "exceptions.toml"


def test_calendar_derives_standard_and_exceptional_months() -> None:
    calendar = load_operational_calendar_config(CALENDAR_PATH)

    january = calendar.expected_profile("2026-01")
    april = calendar.expected_profile("2026-04")
    september = calendar.expected_profile("2026-09")

    assert january["expected_operational_hours"] == 744
    assert january["expected_15min_intervals"] == 2976
    assert january["expected_day_hour_distribution"] == {"24": 31}

    assert april["expected_operational_hours"] == 721
    assert april["expected_15min_intervals"] == 2884
    assert april["expected_day_hour_distribution"] == {
        "24": 29,
        "25": 1,
    }

    assert september["expected_operational_hours"] == 719
    assert september["expected_15min_intervals"] == 2876
    assert september["expected_day_hour_distribution"] == {
        "23": 1,
        "24": 29,
    }


def test_calendar_legacy_adapter_contains_all_2026_months() -> None:
    calendar = load_operational_calendar_config(CALENDAR_PATH)
    legacy = calendar.to_legacy_mapping()

    profiles = cast(
        dict[str, dict[str, object]],
        legacy["expected_month_profiles"],
    )

    assert len(profiles) == 12
    assert profiles["202604"]["expected_operational_hours"] == 721
    assert profiles["202609"]["expected_operational_hours"] == 719
