"""Pruebas de modelos de vista neutrales de presentación."""

from __future__ import annotations

from licitacion_2025_02.application.view_models import (
    IncidentViewModel,
    NavigationViewModel,
    RunExecutionViewModel,
    ViewTone,
    WorkflowRunViewModel,
)


def _workflow(exit_code: int) -> WorkflowRunViewModel:
    return WorkflowRunViewModel(
        run_id="run-1",
        contract_id="licitacion_2025_02",
        period="202606",
        status="PASS" if exit_code == 0 else "FAIL",
        exit_code=exit_code,
        started_at_utc="2026-08-29T00:00:00+00:00",
        finished_at_utc="2026-08-29T00:00:01+00:00",
        duration_seconds=1.0,
        dry_run=False,
        resume=False,
        force=False,
        stages=(),
        error=None,
    )


def test_navigation_defines_product_routes_without_flet_types() -> None:
    navigation = NavigationViewModel.product_default()

    assert [item.route for item in navigation.primary] == [
        "/",
        "/inputs",
        "/execute",
        "/runs",
        "/results",
        "/publications",
    ]
    assert [item.route for item in navigation.secondary] == [
        "/diagnostics",
        "/settings",
        "/about",
    ]
    assert navigation.to_dict()["primary"][0]["screen"] == "home"


def test_incident_extracts_actionable_error_fields() -> None:
    incident = IncidentViewModel.from_exception(
        RuntimeError(
            "[RUN_INPUT_MISSING] Falta el archivo de retiros.\n"
            "Observado: inputs/monthly/202606.csv\n"
            "Esperado: archivo CSV válido\n"
            "Acción: copie el archivo y reintente"
        )
    )

    assert incident.code == "RUN_INPUT_MISSING"
    assert incident.message == "Falta el archivo de retiros."
    assert incident.observed == "inputs/monthly/202606.csv"
    assert incident.expected == "archivo CSV válido"
    assert incident.action == "copie el archivo y reintente"
    assert incident.tone is ViewTone.ERROR


def test_run_execution_derives_cli_exit_code_without_mutating_result() -> None:
    immutable = RunExecutionViewModel(
        mode="IMMUTABLE",
        workflow=_workflow(0),
        plan=None,
        run_dir="C:/runs/run-1",
        manifest={"run_id": "run-1"},
        verification={"status": "FAIL"},
        verification_status="FAIL",
        calculation_status="COMPLETED",
        next_action="inspect_failure",
    )

    assert not immutable.passed
    assert immutable.exit_code == 3
    assert immutable.cli_payload()["manifest"] == {"run_id": "run-1"}

    transient = RunExecutionViewModel(
        mode="TRANSIENT",
        workflow=_workflow(0),
        plan=None,
        run_dir=None,
        manifest=None,
        verification=None,
        verification_status=None,
        calculation_status="PASS",
        next_action="completed",
    )
    assert transient.passed
    assert transient.exit_code == 0
    assert transient.cli_payload()["run_id"] == "run-1"
