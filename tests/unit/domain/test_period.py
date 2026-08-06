"""Pruebas de la representación mensual canónica."""

from __future__ import annotations

from datetime import date

import pytest

from licitacion_2025_02.domain.errors import PeriodError
from licitacion_2025_02.domain.period import (
    Period,
    parse_period,
    period_ids,
    period_ids_full,
    period_year_month,
    semester_id_from_year_month,
    year_month_from_yymm,
)


@pytest.mark.parametrize("value", ["2026-04", "202604", "2604"])
def test_period_accepts_supported_formats(value: str) -> None:
    period = parse_period(value)
    assert period == Period(2026, 4)
    assert period.yyyymm == "202604"
    assert period.yymm == "2604"
    assert period.iso == "2026-04"
    assert period.first_day == date(2026, 4, 1)
    assert period.days_in_month == 30
    assert period.semester_id == "2026S1"
    assert period.month_label_es == "abril 2026"
    assert str(period) == "2026-04"


def test_period_compatibility_helpers() -> None:
    assert period_ids("2026-09") == ("202609", "2609")
    assert period_ids_full("2026-09") == ("202609", "2609", 2026, 9)
    assert period_year_month("2026-09") == ("202609", 2026, 9)
    assert year_month_from_yymm("2609") == (2026, 9)
    assert semester_id_from_year_month(2026, 9) == "2026S2"


@pytest.mark.parametrize("value", ["", "2026-13", "199912", "260", "foo"])
def test_period_rejects_invalid_values(value: str) -> None:
    with pytest.raises(PeriodError):
        parse_period(value)


def test_parse_period_is_idempotent() -> None:
    period = Period(2026, 2)
    assert parse_period(period) is period


def test_period_shift_crosses_year_boundaries() -> None:
    period = Period(2026, 1)

    assert period.shift(-1) == Period(2025, 12)
    assert period.shift(2) == Period(2026, 3)
    assert Period(2026, 12).shift(1) == Period(2027, 1)
