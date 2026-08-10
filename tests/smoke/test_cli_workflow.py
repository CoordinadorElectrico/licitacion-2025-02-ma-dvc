"""Pruebas smoke del selector contractual y del flujo mensual."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from rich.text import Text
from typer.testing import CliRunner

from licitacion_2025_02.application.monthly_orchestrator import (
    MonthlyOrchestrator,
    WorkflowPlan,
)
from licitacion_2025_02.application.preflight import (
    PreflightCheck,
    PreflightReport,
)
from licitacion_2025_02.cli import app
from licitacion_2025_02.domain.workflow import (
    PlanStatus,
    StagePlan,
    WorkflowStage,
)

ROOT = Path(__file__).resolve().parents[2]
runner = CliRunner()


@pytest.mark.smoke
def test_contracts_list_json() -> None:
    result = runner.invoke(
        app,
        ["contracts", "list", "--root", str(ROOT), "--json"],
    )

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload[0]["contract_id"] == "licitacion_2025_02"


@pytest.mark.smoke
def test_plan_json_propagates_failed_plan_without_running(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """El CLI debe propagar un plan fallido mediante JSON y exit code 2."""

    def failed_plan(
        self: MonthlyOrchestrator,
        *,
        from_stage: WorkflowStage | str | None = None,
        to_stage: WorkflowStage | str | None = None,
    ) -> WorkflowPlan:
        del from_stage, to_stage

        missing_input = "data/raw/missing-test-input.csv"

        preflight = PreflightReport(
            contract_id=self.project.contract.contract_id,
            period=self.period.yyyymm,
            status="FAIL",
            checks=(
                PreflightCheck(
                    check_id="workflow.inputs",
                    status="FAIL",
                    message="Falta un insumo operacional de prueba.",
                    details={"missing": [missing_input]},
                ),
            ),
        )

        preflight_stage = StagePlan(
            stage=WorkflowStage.PREFLIGHT,
            title="Preflight",
            status=PlanStatus.BLOCKED,
            reason="El preflight detectó insumos faltantes.",
            missing_inputs=(missing_input,),
            existing_outputs=(),
            cache_signature=None,
        )

        return WorkflowPlan(
            contract_id=self.project.contract.contract_id,
            period=self.period.yyyymm,
            from_stage=WorkflowStage.MA.value,
            to_stage=WorkflowStage.MA.value,
            status="FAIL",
            preflight=preflight,
            stages=(preflight_stage,),
        )

    monkeypatch.setattr(
        MonthlyOrchestrator,
        "plan",
        failed_plan,
    )

    result = runner.invoke(
        app,
        [
            "plan",
            "2026-06",
            "--root",
            str(ROOT),
            "--to",
            "ma",
            "--json",
        ],
    )

    assert result.exit_code == 2

    payload = json.loads(result.stdout)

    assert payload["status"] == "FAIL"
    assert payload["period"] == "202606"
    assert payload["contract_id"] == "licitacion_2025_02"
    assert payload["preflight"]["status"] == "FAIL"
    assert payload["stages"][0]["stage"] == "preflight"


@pytest.mark.smoke
def test_run_help_documents_operational_options() -> None:
    result = runner.invoke(app, ["run", "--help"])

    assert result.exit_code == 0
    output = Text.from_ansi(result.stdout).plain

    for option in (
        "--contract",
        "--dry-run",
        "--from",
        "--to",
        "--resume",
        "--force",
    ):
        assert option in output


@pytest.mark.smoke
@pytest.mark.parametrize(
    "arguments",
    [
        ["config", "check", "--help"],
        ["validate", "excel-ma", "--help"],
        ["export", "--help"],
        ["plan", "--help"],
        ["run", "--help"],
    ],
)
def test_operational_commands_expose_contract_selector(
    arguments: list[str],
) -> None:
    result = runner.invoke(app, arguments)

    assert result.exit_code == 0
    assert "--contract" in Text.from_ansi(result.stdout).plain
