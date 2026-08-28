"""Adaptadores de configuración, archivos, runtime, rutas y referencias."""

from .excel import recalculate_workbook_with_excel
from .os_integration import open_path
from .process_runner import ProcessEvent, ProcessResult, ProcessRunner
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
from .runtime_encoding import (
    RuntimeEncodingReport,
    bootstrap_runtime_encoding,
    runtime_encoding_report,
    utf8_child_environment,
)
from .workbook_io import SavableWorkbook, save_workbook_atomic
from .workflow_cache import FileHashIndex, WorkflowCache
from .workspace import WorkspaceLayout, resolve_workspace

__all__ = [
    "FileHashIndex",
    "ProcessEvent",
    "ProcessResult",
    "ProcessRunner",
    "RuntimeEncodingReport",
    "SavableWorkbook",
    "WorkflowCache",
    "WorkspaceLayout",
    "bootstrap_runtime_encoding",
    "load_contract_config",
    "load_cpi_dataset_config",
    "load_cpi_observations",
    "load_modulation_factors",
    "load_modulation_registry",
    "load_operational_calendar_config",
    "open_path",
    "recalculate_workbook_with_excel",
    "resolve_workspace",
    "runtime_encoding_report",
    "save_workbook_atomic",
    "utf8_child_environment",
]
