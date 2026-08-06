"""Núcleo de dominio independiente de interfaces y formatos de archivo."""

from .calendar_config import (
    CalendarException,
    CalendarExceptionKind,
    OperationalCalendarConfig,
)
from .contract import (
    ContractConfig,
    MaThresholds,
    OfferPointConfig,
    ZoneId,
)
from .ma import calculate_ma, calculate_pci, classify_ma_band
from .models import (
    IndexedEnergyPriceResult,
    IndexWindowResult,
    MaBand,
    MaCalculationResult,
)
from .period import Period, parse_period
from .pricing import (
    calculate_cpi_base_index,
    calculate_cpi_period_index,
    calculate_indexed_energy_price,
)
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
    "IndexWindowResult",
    "IndexedEnergyPriceResult",
    "MaBand",
    "MaCalculationResult",
    "MaThresholds",
    "ModulationDatasetConfig",
    "ModulationFactor",
    "ModulationRegistry",
    "OfferPointConfig",
    "OperationalCalendarConfig",
    "Period",
    "ZoneId",
    "calculate_cpi_base_index",
    "calculate_cpi_period_index",
    "calculate_indexed_energy_price",
    "calculate_ma",
    "calculate_pci",
    "classify_ma_band",
    "parse_period",
]
