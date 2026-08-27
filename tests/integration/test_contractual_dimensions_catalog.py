"""Integración del maestro contractual CNE con licitación y flujo mensual."""

from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.application.contract_allocation_service import (
    load_contractual_dimension_catalog,
    validate_contractual_catalog,
)
from licitacion_2025_02.application.monthly_workflow import MonthlyWorkflowBuilder
from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.domain.contractual_dimensions import AssignmentMethod

ROOT = Path(__file__).resolve().parents[2]
CATALOG_PATH = ROOT / "inputs/master/dvc/dimensiones_contractuales_licitacion_2025_02.csv"
OWNERS_PATH = ROOT / "inputs/master/dvc/propietarios_objetivo_licitacion_2025_02.csv"


def test_productive_catalog_has_full_explicit_coverage() -> None:
    project = load_project_configuration(ROOT)
    catalog = load_contractual_dimension_catalog(
        CATALOG_PATH,
        contract_id=project.contract.contract_id,
    )
    summary = validate_contractual_catalog(
        catalog,
        tender=project.tender,
        contract=project.contract,
        legacy_owners_path=OWNERS_PATH,
    )
    current = catalog.entries_for_period("2026-06")

    assert summary.entries == 48
    assert summary.direct_entries == 21
    assert summary.dx_entries == 27
    assert summary.balance_groups == 16
    assert summary.concessions == 10
    assert summary.blocks == ("A", "B", "C")
    assert len({entry.nombre_corto for entry in current}) == 48
    assert all(entry.grupo_balance_id for entry in current)
    assert all(entry.bloque_id.value in {"A", "B", "C"} for entry in current)

    direct = [entry for entry in current if entry.metodo_asignacion == AssignmentMethod.DIRECTO]
    assert {
        (entry.codigo_contrato_directo, entry.suministrador_directo_id) for entry in direct
    } == {("2025/02", "ENEL_GENERACION")}


def test_workflow_snapshots_contractual_dimensions_as_input() -> None:
    project = load_project_configuration(ROOT)
    builder = MonthlyWorkflowBuilder(project, "2026-06")

    assert builder.paths.contractual_dimensions == CATALOG_PATH.resolve()
    assert builder.paths.contractual_dimensions in builder.paths.external_inputs
    assert project.tender.data_source("contractual_dimensions").schema_id == (
        "contractual_dimension_entry@1.0.0"
    )
