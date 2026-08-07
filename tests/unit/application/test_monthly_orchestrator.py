"""Pruebas del orquestador mensual."""

from __future__ import annotations

from pathlib import Path

import pytest

import licitacion_2025_02.application.monthly_orchestrator as orchestrator_module
from licitacion_2025_02.application.preflight import (
    PreflightCheck,
    PreflightReport,
)
from licitacion_2025_02.application.project_configuration import (
    load_project_configuration,
)
from licitacion_2025_02.domain.workflow import (
    EXIT_PREFLIGHT_FAILED,
    WorkflowStage,
)

ROOT = Path(__file__).resolve().parents[3]


def test_orchestrator_selects_inclusive_range_and_keeps_preflight() -> None:
    project = load_project_configuration(ROOT)
    orchestrator = orchestrator_module.MonthlyOrchestrator(project, "2026-06")

    selected = orchestrator.select(
        WorkflowStage.LOSSES,
        WorkflowStage.CONTROLS,
    )

    assert [definition.stage for definition in selected] == [
        WorkflowStage.PREFLIGHT,
        WorkflowStage.LOSSES,
        WorkflowStage.PURCHASE_POINT_ENERGY,
        WorkflowStage.DVC,
        WorkflowStage.CONTROLS,
    ]


def test_orchestrator_rejects_inverted_range() -> None:
    project = load_project_configuration(ROOT)
    orchestrator = orchestrator_module.MonthlyOrchestrator(project, "2026-06")

    with pytest.raises(ValueError, match="no puede ubicarse después"):
        orchestrator.select(WorkflowStage.DVC, WorkflowStage.MA)


def test_orchestrator_stops_before_execution_when_preflight_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project = load_project_configuration(ROOT)

    def failing_preflight(*_args: object, **_kwargs: object) -> PreflightReport:
        return PreflightReport(
            contract_id=project.contract.contract_id,
            period="202606",
            status="FAIL",
            checks=(
                PreflightCheck(
                    check_id="workflow.inputs",
                    status="FAIL",
                    message="Insumo sintético faltante.",
                    details={"missing": ["synthetic_missing_input.csv"]},
                ),
            ),
        )

    monkeypatch.setattr(orchestrator_module, "run_preflight", failing_preflight)
    orchestrator = orchestrator_module.MonthlyOrchestrator(
        project,
        "2026-06",
        capture_output=True,
    )

    report = orchestrator.run(dry_run=True, to_stage=WorkflowStage.MA)

    assert report.exit_code == EXIT_PREFLIGHT_FAILED
    assert report.status == "FAIL"
    assert report.error is not None
