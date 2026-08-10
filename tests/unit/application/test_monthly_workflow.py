"""Pruebas de construcción del grafo mensual."""

from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.application.monthly_workflow import MonthlyWorkflowBuilder
from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.domain.workflow import WORKFLOW_ORDER, WorkflowStage

ROOT = Path(__file__).resolve().parents[3]


def test_builder_creates_complete_ordered_graph() -> None:
    project = load_project_configuration(ROOT)
    builder = MonthlyWorkflowBuilder(project, "2026-06")
    definitions = builder.definitions()

    assert tuple(item.stage for item in definitions) == WORKFLOW_ORDER
    assert definitions[1].stage == WorkflowStage.MA
    assert [command.command_id for command in definitions[1].commands] == [
        "extraer_cmg_barras",
        "calcular_mai_15min",
    ]
    assert "--contract-config" in definitions[1].commands[0].argv
    assert builder.paths.assignment_dx.as_posix().endswith(
        "inputs/monthly/202606/dvc/asignacion_dx/Asignacion DX 2606Def.csv"
    )
    assert builder.paths.fr_workbook.as_posix().endswith(
        "inputs/semester/2026S1/dvc/factores_referenciacion/FR_Tablas_1erSem2026.xlsx"
    )
    assert builder.paths.controls_report.as_posix().endswith(
        "reports/validation/202606/validation_report.json"
    )
    assert builder.paths.controls_report_csv.as_posix().endswith(
        "reports/validation/202606/validation_report.csv"
    )
    assert builder.paths.controls_report_xlsx.as_posix().endswith(
        "reports/validation/202606/validation_report.xlsx"
    )


def test_builder_selects_modulation_by_contract_validity() -> None:
    project = load_project_configuration(ROOT)

    march = MonthlyWorkflowBuilder(project, "2026-03")
    april = MonthlyWorkflowBuilder(project, "2026-04")

    assert march.paths.modulation_dataset.name.endswith("ds_20t_2025.csv")
    assert april.paths.modulation_dataset.name.endswith("ds_4t_2026.csv")
