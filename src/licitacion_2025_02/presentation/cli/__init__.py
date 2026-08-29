"""Adaptador de consola: Typer para entrada y Rich para salida."""

from .events import RichEventSink
from .renderers import (
    render_alias_index,
    render_configuration,
    render_contract_detail,
    render_contracts,
    render_doctor,
    render_finalize_range,
    render_finalize_run,
    render_performance,
    render_plan,
    render_range,
    render_run,
    render_run_detail,
    render_runs,
    render_workspace,
)

__all__ = [
    "RichEventSink",
    "render_alias_index",
    "render_configuration",
    "render_contract_detail",
    "render_contracts",
    "render_doctor",
    "render_finalize_range",
    "render_finalize_run",
    "render_performance",
    "render_plan",
    "render_range",
    "render_run",
    "render_run_detail",
    "render_runs",
    "render_workspace",
]
