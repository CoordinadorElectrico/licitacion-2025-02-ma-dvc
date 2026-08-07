"""Adaptadores de configuración, archivos, Excel, rutas y referencias."""

from .excel import recalculate_workbook_with_excel
from .process_runner import ProcessResult, ProcessRunner
from .project_config import (
    load_contract_config,
    load_cpi_dataset_config,
    load_modulation_registry,
    load_operational_calendar_config,
)
from .reference_repository import (
    load_cpi_observations,
    load_modulation_factors,
)
from .workbook_io import SavableWorkbook, save_workbook_atomic
from .workflow_cache import FileHashIndex, WorkflowCache

__all__ = [
    "FileHashIndex",
    "ProcessResult",
    "ProcessRunner",
    "SavableWorkbook",
    "WorkflowCache",
    "load_contract_config",
    "load_cpi_dataset_config",
    "load_cpi_observations",
    "load_modulation_factors",
    "load_modulation_registry",
    "load_operational_calendar_config",
    "recalculate_workbook_with_excel",
    "save_workbook_atomic",
]
