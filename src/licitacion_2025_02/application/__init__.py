"""Servicios de aplicación y contexto de ejecución."""

from .configuration_validation import (
    ConfigurationCheck,
    ConfigurationValidationReport,
    validate_project_configuration,
)
from .contract_selection import ContractCatalog, ContractProfile
from .dvc_engine import (
    PurchasePointDistributionCalculation,
    PurchasePointEnergyCalculation,
    aggregate_dvc_hour_records,
    calculate_dvc_interval_record,
    calculate_purchase_point_distribution,
)
from .excel_ma_validation import (
    ExcelMaValidationReport,
    ExcelMaZoneValidation,
    validate_excel_ma,
)
from .legacy_export import LegacyExportReport, export_v03
from .monthly_controls import MonthlyControlReport, run_monthly_controls
from .monthly_orchestrator import (
    MonthlyOrchestrator,
    WorkflowPlan,
    WorkflowRunReport,
)
from .monthly_workflow import MonthlyPaths, MonthlyWorkflowBuilder
from .preflight import PreflightReport, run_preflight
from .project_configuration import (
    DEFAULT_CONTRACT_PATH,
    ProjectConfiguration,
    load_project_configuration,
)
from .run_context import RunContext
from .run_legacy_export import (
    LegacyRunExportResult,
    export_run_v03,
    verify_legacy_export,
)

__all__ = [
    "DEFAULT_CONTRACT_PATH",
    "ConfigurationCheck",
    "ConfigurationValidationReport",
    "ContractCatalog",
    "ContractProfile",
    "ExcelMaValidationReport",
    "ExcelMaZoneValidation",
    "LegacyExportReport",
    "LegacyRunExportResult",
    "MonthlyControlReport",
    "MonthlyOrchestrator",
    "MonthlyPaths",
    "MonthlyWorkflowBuilder",
    "PreflightReport",
    "ProjectConfiguration",
    "PurchasePointDistributionCalculation",
    "PurchasePointEnergyCalculation",
    "RunContext",
    "WorkflowPlan",
    "WorkflowRunReport",
    "aggregate_dvc_hour_records",
    "calculate_dvc_interval_record",
    "calculate_purchase_point_distribution",
    "export_run_v03",
    "export_v03",
    "load_project_configuration",
    "run_monthly_controls",
    "run_preflight",
    "validate_excel_ma",
    "validate_project_configuration",
    "verify_legacy_export",
]
