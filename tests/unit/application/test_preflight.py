"""Pruebas del preflight mensual."""

from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.application.preflight import run_preflight
from licitacion_2025_02.application.project_configuration import (
    load_project_configuration,
)
from licitacion_2025_02.domain.workflow import StageDefinition, WorkflowStage

ROOT = Path(__file__).resolve().parents[3]


def test_preflight_reports_missing_operational_inputs(tmp_path: Path) -> None:
    project = load_project_configuration(ROOT)
    missing_input = tmp_path / "cmg2606_15min_formateado.csv"
    definitions = (
        StageDefinition(
            stage=WorkflowStage.MA,
            title="MA",
            description="Etapa sintética para probar insumos faltantes.",
            commands=(),
            inputs=(missing_input,),
            outputs=(),
            signature_inputs=(missing_input,),
        ),
    )

    report = run_preflight(project, "2026-06", definitions)

    assert report.status == "FAIL"
    input_check = next(check for check in report.checks if check.check_id == "workflow.inputs")
    assert input_check.details is not None
    missing = input_check.details.get("missing")
    assert isinstance(missing, list)
    assert missing_input.resolve().as_posix() in missing


def test_preflight_rejects_period_outside_supply() -> None:
    project = load_project_configuration(ROOT)

    report = run_preflight(project, "2027-01", ())

    contract_check = next(check for check in report.checks if check.check_id == "contract.period")
    assert contract_check.status == "FAIL"
