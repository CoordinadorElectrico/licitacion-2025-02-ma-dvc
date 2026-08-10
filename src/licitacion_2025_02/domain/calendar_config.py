"""Configuración tipada de excepciones del calendario operacional."""

from __future__ import annotations

from collections import Counter
from datetime import date
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .period import Period, parse_period


class StrictModel(BaseModel):
    """Base inmutable y estricta para configuración de calendario."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )


class CalendarExceptionKind(StrEnum):
    """Tipos soportados de excepción operacional."""

    EXTRA_HOUR = "extra_hour"
    MISSING_HOUR = "missing_hour"


class CalendarException(StrictModel):
    """Excepción diaria respecto del perfil estándar de 24 horas."""

    event_id: str = Field(min_length=1)
    operational_date: date
    kind: CalendarExceptionKind
    extra_hours: tuple[int, ...] = ()
    missing_hours: tuple[int, ...] = ()
    source_reference: str = Field(min_length=1)
    notes: str | None = None

    @model_validator(mode="after")
    def validate_exception(self) -> CalendarException:
        """Valida la coherencia interna de la excepción operacional."""

        if self.kind == CalendarExceptionKind.EXTRA_HOUR and (
            not self.extra_hours or self.missing_hours
        ):
            raise ValueError(
                "Una excepción extra_hour debe declarar extra_hours y no missing_hours."
            )

        if self.kind == CalendarExceptionKind.MISSING_HOUR and (
            not self.missing_hours or self.extra_hours
        ):
            raise ValueError(
                "Una excepción missing_hour debe declarar missing_hours y no extra_hours."
            )

        all_hours = self.extra_hours + self.missing_hours

        if any(hour < 1 or hour > 25 for hour in all_hours):
            raise ValueError("Las horas operacionales excepcionales deben estar entre 1 y 25.")

        if len(set(all_hours)) != len(all_hours):
            raise ValueError("Las horas excepcionales no pueden repetirse.")

        return self

    @property
    def expected_operational_hours(self) -> tuple[int, ...]:
        """Entrega las horas esperadas del día operacional excepcional."""

        standard_hours = set(range(1, 25))

        if self.kind == CalendarExceptionKind.EXTRA_HOUR:
            standard_hours.update(self.extra_hours)
        else:
            standard_hours.difference_update(self.missing_hours)

        return tuple(sorted(standard_hours))


class OperationalCalendarConfig(StrictModel):
    """Calendario operacional y cobertura validada por el proyecto."""

    schema_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    calendar_id: str = Field(min_length=1)
    timezone: str = Field(min_length=1)
    granularity_minutes: int = Field(gt=0)
    standard_hours_per_day: int = Field(default=24, gt=0)
    coverage_start: date
    coverage_end: date
    exceptions: tuple[CalendarException, ...] = ()

    @model_validator(mode="after")
    def validate_calendar(self) -> OperationalCalendarConfig:
        """Valida cobertura, granularidad y unicidad de excepciones."""

        if self.coverage_start > self.coverage_end:
            raise ValueError("La cobertura inicial del calendario supera la fecha final.")

        exception_dates = [exception.operational_date for exception in self.exceptions]

        if len(exception_dates) != len(set(exception_dates)):
            raise ValueError("Solo puede existir una excepción por fecha operacional.")

        for exception in self.exceptions:
            if not (self.coverage_start <= exception.operational_date <= self.coverage_end):
                raise ValueError(
                    f"La excepción {exception.event_id!r} está fuera de la cobertura declarada."
                )

        if 60 % self.granularity_minutes != 0:
            raise ValueError("La granularidad debe dividir exactamente una hora.")

        return self

    @property
    def intervals_per_hour(self) -> int:
        """Cantidad de intervalos dentro de cada hora operacional."""

        return 60 // self.granularity_minutes

    def exception_for_date(
        self,
        value: date,
    ) -> CalendarException | None:
        """Obtiene la excepción aplicable a una fecha, si existe."""

        for exception in self.exceptions:
            if exception.operational_date == value:
                return exception

        return None

    def expected_profile(
        self,
        period: str | Period,
    ) -> dict[str, object]:
        """Deriva el perfil mensual esperado desde calendario y excepciones."""

        parsed = parse_period(period)

        coverage_first_month = date(
            self.coverage_start.year,
            self.coverage_start.month,
            1,
        )
        coverage_last_month = date(
            self.coverage_end.year,
            self.coverage_end.month,
            1,
        )

        if parsed.first_day < coverage_first_month:
            raise ValueError(f"El período {parsed.iso} está antes de la cobertura del calendario.")

        if parsed.first_day > coverage_last_month:
            raise ValueError(
                f"El período {parsed.iso} está después de la cobertura del calendario."
            )

        day_counts: Counter[str] = Counter()
        total_hours = 0
        exceptional_dates: list[str] = []

        for day_number in range(1, parsed.days_in_month + 1):
            operational_date = date(
                parsed.year,
                parsed.month,
                day_number,
            )
            exception = self.exception_for_date(operational_date)

            if exception is None:
                hours = self.standard_hours_per_day
            else:
                hours = len(exception.expected_operational_hours)
                exceptional_dates.append(operational_date.isoformat())

            day_counts[str(hours)] += 1
            total_hours += hours

        total_intervals = total_hours * self.intervals_per_hour

        profile_name = "standard_month"

        if day_counts.get("25", 0):
            profile_name = "extra_hour_month"
        elif day_counts.get("23", 0):
            profile_name = "missing_hour_month"

        return {
            "period": parsed.yyyymm,
            "expected_day_count": parsed.days_in_month,
            "expected_operational_hours": total_hours,
            "expected_15min_intervals": total_intervals,
            "expected_15min_intervals_per_zone": total_intervals,
            "expected_day_hour_distribution": dict(sorted(day_counts.items())),
            "profile": profile_name,
            "exceptional_operational_dates": exceptional_dates,
        }

    def to_legacy_mapping(self) -> dict[str, object]:
        """Entrega un mapping compatible con los pasos productivos de v0.3.1."""

        start = Period(
            self.coverage_start.year,
            self.coverage_start.month,
        )
        end = Period(
            self.coverage_end.year,
            self.coverage_end.month,
        )

        profiles: dict[str, dict[str, object]] = {}

        year = start.year
        month = start.month

        while (year, month) <= (end.year, end.month):
            current = Period(year, month)
            profiles[current.yyyymm] = self.expected_profile(current)

            if month == 12:
                year += 1
                month = 1
            else:
                month += 1

        events_by_year: dict[str, list[dict[str, object]]] = {}
        for exception in self.exceptions:
            expected_hours = list(exception.expected_operational_hours)
            event: dict[str, object] = {
                "event_id": exception.event_id,
                "operational_date": exception.operational_date.isoformat(),
                "affected_month": f"{exception.operational_date:%Y%m}",
                "expected_day_hours": len(expected_hours),
                "expected_day_15min_intervals": (len(expected_hours) * self.intervals_per_hour),
                "expected_operational_hours": expected_hours,
                "source_reference": exception.source_reference,
            }
            if exception.kind == CalendarExceptionKind.EXTRA_HOUR:
                event["event_type"] = "day_with_extra_operational_hour"
            else:
                event["event_type"] = "day_with_missing_operational_hour"
                event["expected_missing_operational_hours"] = list(exception.missing_hours)

            events_by_year.setdefault(str(exception.operational_date.year), []).append(event)

        return {
            "calendar_model": {
                "timezone_reference": self.timezone,
                "granularity": f"{self.granularity_minutes}min",
                "intervals_per_operational_hour": self.intervals_per_hour,
                "expected_month_profiles": profiles,
            },
            "expected_month_profiles": profiles,
            "known_operational_calendar_events": events_by_year,
            "exceptions": [exception.model_dump(mode="json") for exception in self.exceptions],
        }


__all__ = [
    "CalendarException",
    "CalendarExceptionKind",
    "OperationalCalendarConfig",
]
