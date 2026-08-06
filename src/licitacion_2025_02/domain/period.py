"""Representación canónica de períodos mensuales."""

from __future__ import annotations

import calendar as stdlib_calendar
import re
from dataclasses import dataclass
from datetime import date

from .errors import PeriodError

_PERIOD_YYYY_MM_RE = re.compile(r"^(?P<year>\d{4})[-_/]?(?P<month>\d{2})$")
_PERIOD_YYMM_RE = re.compile(r"^(?P<year>\d{2})(?P<month>\d{2})$")
_MONTHS_ES = (
    "",
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)


@dataclass(frozen=True, order=True, slots=True)
class Period:
    """Período mensual normalizado.

    Se aceptan las representaciones históricas del proyecto: ``YYYY-MM``,
    ``YYYYMM`` y ``YYMM``. La representación interna siempre conserva año de
    cuatro dígitos y mes numérico.
    """

    year: int
    month: int

    def __post_init__(self) -> None:
        if self.year < 2000 or self.year > 9999:
            raise PeriodError(f"Año fuera de rango soportado: {self.year}.")
        if not 1 <= self.month <= 12:
            raise PeriodError(f"Mes fuera de rango: {self.month}.")

    @classmethod
    def parse(cls, value: str | Period) -> Period:
        if isinstance(value, cls):
            return value

        text = str(value).strip()
        match = _PERIOD_YYYY_MM_RE.fullmatch(text)
        if match:
            return cls(int(match.group("year")), int(match.group("month")))

        match = _PERIOD_YYMM_RE.fullmatch(text)
        if match:
            return cls(2000 + int(match.group("year")), int(match.group("month")))

        raise PeriodError(
            f"Formato de período no reconocido: {value!r}. Use YYYY-MM, YYYYMM o YYMM."
        )

    def shift(self, months: int) -> Period:
        """Desplaza el período una cantidad entera de meses."""

        absolute_month = self.year * 12 + (self.month - 1) + months
        year, zero_based_month = divmod(absolute_month, 12)
        return Period(year, zero_based_month + 1)

    @property
    def yyyymm(self) -> str:
        return f"{self.year}{self.month:02d}"

    @property
    def yymm(self) -> str:
        return f"{self.year % 100:02d}{self.month:02d}"

    @property
    def iso(self) -> str:
        return f"{self.year}-{self.month:02d}"

    @property
    def first_day(self) -> date:
        return date(self.year, self.month, 1)

    @property
    def days_in_month(self) -> int:
        return stdlib_calendar.monthrange(self.year, self.month)[1]

    @property
    def semester(self) -> int:
        return 1 if self.month <= 6 else 2

    @property
    def semester_id(self) -> str:
        return f"{self.year}S{self.semester}"

    @property
    def month_label_es(self) -> str:
        return f"{_MONTHS_ES[self.month]} {self.year}"

    def __str__(self) -> str:
        return self.iso


def parse_period(value: str | Period) -> Period:
    """Parsea un período y devuelve su representación canónica."""

    return Period.parse(value)


def period_ids(value: str | Period) -> tuple[str, str]:
    """Compatibilidad: devuelve ``(YYYYMM, YYMM)``."""

    period = parse_period(value)
    return period.yyyymm, period.yymm


def period_ids_full(value: str | Period) -> tuple[str, str, int, int]:
    """Compatibilidad: devuelve ``(YYYYMM, YYMM, año, mes)``."""

    period = parse_period(value)
    return period.yyyymm, period.yymm, period.year, period.month


def period_year_month(value: str | Period) -> tuple[str, int, int]:
    """Compatibilidad: devuelve ``(YYYYMM, año, mes)``."""

    period = parse_period(value)
    return period.yyyymm, period.year, period.month


def year_month(value: str | Period) -> tuple[int, int]:
    """Devuelve ``(año, mes)`` para el período indicado."""

    period = parse_period(value)
    return period.year, period.month


def year_month_from_yymm(value: str) -> tuple[int, int]:
    """Convierte el identificador histórico YYMM en año y mes."""

    text = str(value).strip()
    match = _PERIOD_YYMM_RE.fullmatch(text)
    if not match:
        raise PeriodError(f"YYMM inválido: {value!r}.")
    period = Period(2000 + int(match.group("year")), int(match.group("month")))
    return period.year, period.month


def semester_id_from_year_month(year: int, month: int) -> str:
    """Devuelve el identificador semestral ``YYYYS1`` o ``YYYYS2``."""

    return Period(year, month).semester_id


__all__ = [
    "Period",
    "parse_period",
    "period_ids",
    "period_ids_full",
    "period_year_month",
    "semester_id_from_year_month",
    "year_month",
    "year_month_from_yymm",
]
