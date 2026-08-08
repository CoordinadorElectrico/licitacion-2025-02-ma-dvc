"""Núcleo de dominio independiente de interfaces y formatos de archivo."""

from .allocation import AssignmentResult, assign_contract_energy, calculate_assignment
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
    DvcConfig,
    MaThresholds,
    OfferPointConfig,
    WorkflowConfig,
    ZoneId,
)
from .dvc import (
    DvcHourCalculation,
    DvcIntervalCalculation,
    DvcIntervalContribution,
    aggregate_dvc_hour,
    calculate_dvc_interval,
    calculate_equivalent_ma,
    value_dvc,
)
from .energy import (
    DEFAULT_DVC_ENERGY_CONVENTION,
    DvcEnergyConvention,
    calculate_purchase_point_energy_kwh,
    convert_purchase_energy_to_equivalent_mwh,
)
from .losses import apply_loss_factor
from .ma import calculate_ma, calculate_pci, classify_ma_band
from .models import (
    IndexedEnergyPriceResult,
    IndexWindowResult,
    MaBand,
    MaCalculationResult,
)
from .modulation import apply_modulation, calculate_modulation_factor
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
from .referencing import (
    PurchasePointAllocation,
    ReferenceFactor,
    ReferenceRestrictionResult,
    RestrictedReferenceFactor,
    apply_purchase_point_restrictions,
    distribute_by_reference_factor,
)
from .tender import (
    ElectricalPointConfig,
    TenderCapabilities,
    TenderProcessType,
    TenderSpecification,
    TenderZoneConfig,
)
from .workflow import ExecutionStatus, PlanStatus, WorkflowStage

__all__ = [
    "DEFAULT_DVC_ENERGY_CONVENTION",
    "AssignmentResult",
    "CalendarException",
    "CalendarExceptionKind",
    "ContractConfig",
    "CpiDatasetConfig",
    "CpiObservation",
    "DVCHourV2",
    "DVCIntervalV2",
    "DvcConfig",
    "DvcEnergyConvention",
    "DvcHourCalculation",
    "DvcIntervalCalculation",
    "DvcIntervalContribution",
    "ElectricalPointConfig",
    "EnergiaPuntoCompraIntervalV2",
    "ExecutionStatus",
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
    "PlanStatus",
    "PurchasePointAllocation",
    "ReferenceFactor",
    "ReferenceRestrictionResult",
    "RestrictedReferenceFactor",
    "RetiroAsignadoIntervalV2",
    "TenderCapabilities",
    "TenderProcessType",
    "TenderSpecification",
    "TenderZoneConfig",
    "WorkflowConfig",
    "WorkflowStage",
    "ZoneId",
    "aggregate_dvc_hour",
    "apply_loss_factor",
    "apply_modulation",
    "apply_purchase_point_restrictions",
    "assign_contract_energy",
    "calculate_assignment",
    "calculate_cpi_base_index",
    "calculate_cpi_period_index",
    "calculate_dvc_interval",
    "calculate_equivalent_ma",
    "calculate_indexed_energy_price",
    "calculate_ma",
    "calculate_modulation_factor",
    "calculate_pci",
    "calculate_purchase_point_energy_kwh",
    "classify_ma_band",
    "convert_purchase_energy_to_equivalent_mwh",
    "distribute_by_reference_factor",
    "parse_period",
    "value_dvc",
]
