"""Núcleo de dominio independiente de interfaces y formatos de archivo."""

from .calendar_config import CalendarException, CalendarExceptionKind, OperationalCalendarConfig
from .contract import ContractConfig, MaThresholds, OfferPointConfig, ZoneId
from .period import Period, parse_period
from .reference_data import (
    CpiDatasetConfig,
    CpiObservation,
    ModulationDatasetConfig,
    ModulationFactor,
    ModulationRegistry,
)

__all__ = [
    "CalendarException",
    "CalendarExceptionKind",
    "ContractConfig",
    "CpiDatasetConfig",
    "CpiObservation",
    "MaThresholds",
    "ModulationDatasetConfig",
    "ModulationFactor",
    "ModulationRegistry",
    "OfferPointConfig",
    "OperationalCalendarConfig",
    "Period",
    "ZoneId",
    "parse_period",
]
