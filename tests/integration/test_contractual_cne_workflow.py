"""Prueba de integración del camino productivo contractual CNE."""

from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.application.monthly_workflow import MonthlyWorkflowBuilder
from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.domain.workflow import StageDefinition, WorkflowStage

ROOT = Path(__file__).resolve().parents[2]


def _stage(builder: MonthlyWorkflowBuilder, stage: WorkflowStage) -> StageDefinition:
    return next(item for item in builder.definitions() if item.stage == stage)


def test_workflow_preserves_cne_identity_until_dvc() -> None:
    project = load_project_configuration(ROOT)
    builder = MonthlyWorkflowBuilder(project, "2026-06")

    allocation = _stage(builder, WorkflowStage.DX_ALLOCATION)
    assert [command.command_id for command in allocation.commands] == [
        "calcular_factores_asignacion_dx",
        "generar_porciones_contractuales_cne",
    ]
    assert builder.paths.contract_portions in allocation.outputs

    assigned = _stage(builder, WorkflowStage.ASSIGNED_WITHDRAWALS)
    assert [command.command_id for command in assigned.commands] == [
        "construir_retiros_asignados_15min",
        "construir_retiros_asignados_cne_15min",
    ]
    assert set(builder.paths.assigned_withdrawals_contract_by_zone.values()).issubset(
        assigned.outputs
    )

    purchase = _stage(builder, WorkflowStage.PURCHASE_POINT_ENERGY)
    assert [command.command_id for command in purchase.commands] == [
        "construir_energia_punto_compra_cne_15min"
    ]
    assert set(builder.paths.assigned_withdrawals_contract_by_zone.values()).issubset(
        purchase.inputs
    )
    assert set(builder.paths.purchase_energy_contract_by_zone.values()).issubset(purchase.outputs)

    dvc = _stage(builder, WorkflowStage.DVC)
    assert [command.command_id for command in dvc.commands] == ["generar_dvc_cne"]
    assert set(builder.paths.purchase_energy_contract_by_zone.values()).issubset(dvc.inputs)
    assert builder.paths.dvc_contract_interval in dvc.outputs
    assert builder.paths.dvc_contract_summary_csv in dvc.outputs
    assert builder.paths.dvc_contract_reconciliation in dvc.outputs


def test_contractual_paths_are_stable_and_month_scoped() -> None:
    project = load_project_configuration(ROOT)
    paths = MonthlyWorkflowBuilder(project, "2026-06").paths

    assert paths.contract_portions.name == "porciones_contractuales_cne__202606.csv"
    assert (
        paths.assigned_withdrawals_contract_by_zone[
            next(iter(paths.assigned_withdrawals_contract_by_zone))
        ].parent.name
        == "retiros_asignados_15min"
    )
    assert paths.dvc_contract_interval.name == "dvc_cne_15min__202606.csv"
    assert paths.dvc_contract_summary_csv.name == "dvc_cne_resumen__202606.csv"
    assert paths.dvc_contract_reconciliation.name == "dvc_cne_conciliacion__202606.json"
