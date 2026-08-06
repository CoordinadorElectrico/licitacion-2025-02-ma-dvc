"""Núcleo de dominio independiente de interfaces y formatos de archivo."""

from .artifacts import (
    DVCHourV2,
    DVCIntervalV2,
    EnergiaPuntoCompraIntervalV2,
    MAIntervalV2,
    RetiroAsignadoIntervalV2,
)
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
    "DVCHourV2",
    "DVCIntervalV2",
    "EnergiaPuntoCompraIntervalV2",
    "IndexWindowResult",
    "IndexedEnergyPriceResult",
    "MAIntervalV2",
    "MaBand",
    "MaCalculationResult",
    "MaThresholds",
    "ModulationDatasetConfig",
    "ModulationFactor",
    "ModulationRegistry",
    "OfferPointConfig",
    "OperationalCalendarConfig",
    "Period",
    "RetiroAsignadoIntervalV2",
    "ZoneId",
    "calculate_cpi_base_index",
    "calculate_cpi_period_index",
    "calculate_indexed_energy_price",
    "calculate_ma",
    "calculate_pci",
    "classify_ma_band",
    "parse_period",
]
