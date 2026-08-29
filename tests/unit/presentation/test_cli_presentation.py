"""Pruebas de la presentación Rich desacoplada de Typer."""

from __future__ import annotations

from io import StringIO

from rich.console import Console

from licitacion_2025_02.application.events import EventKind, EventPublisher
from licitacion_2025_02.application.view_models import (
    AliasIndexViewModel,
    ArtifactLocationViewModel,
    ConfigurationCheckViewModel,
    ConfigurationViewModel,
    ContractDetailViewModel,
    ContractSummaryViewModel,
    DoctorCheckViewModel,
    DoctorViewModel,
    FinalizationStepViewModel,
    FinalizeRangeViewModel,
    FinalizeRunViewModel,
    OfferPointViewModel,
    PerformanceAssessmentViewModel,
    PerformanceCheckViewModel,
    PreflightCheckViewModel,
    RangeExecutionViewModel,
    RunArtifactsViewModel,
    RunCatalogEntryViewModel,
    RunExecutionViewModel,
    WorkflowPlanViewModel,
    WorkflowRunViewModel,
    WorkflowStagePlanViewModel,
    WorkflowStageResultViewModel,
    WorkspaceViewModel,
)
from licitacion_2025_02.presentation.cli.events import RichEventSink
from licitacion_2025_02.presentation.cli.renderers import (
    render_alias,
    render_artifact,
    render_configuration,
    render_contract,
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


def _console() -> tuple[Console, StringIO]:
    stream = StringIO()
    return Console(file=stream, force_terminal=False, width=180), stream


def _run_entry() -> RunCatalogEntryViewModel:
    return RunCatalogEntryViewModel(
        period="202606",
        finished_at_local="2026-08-29T00:00:00-04:00",
        run_id="202606-run-test",
        short_run_id="run-test",
        application_version="v0.4.10",
        git_commit="abcdef1",
        calculation_status="COMPLETED",
        economic_status="PASS",
        performance_status="PASS",
        eligibility_status="ELIGIBLE",
        publicable=True,
        published=True,
        package_status="VERIFIED",
        dvc_total_usd="123.45",
        duration_seconds=1.0,
        next_action="completed",
        aliases=("current",),
        artifacts=RunArtifactsViewModel(
            run_dir="C:/runs/run-test",
            manifest="C:/runs/run-test/run_manifest.json",
            technical_report=None,
            dvc_summary=None,
            cne_summary=None,
            publication_dir=None,
            package="C:/packages/run-test.zip",
        ),
    )


def test_rich_event_sink_renders_stage_progress_and_incident() -> None:
    console, stream = _console()
    sink = RichEventSink(console)
    publisher = EventPublisher("workflow.run", sink, operation_id="op-1")

    publisher.emit(
        EventKind.STAGE_STARTED,
        "Preflight · validación",
        stage="preflight",
        current=1,
        total=2,
    )
    publisher.emit(
        EventKind.PROGRESS,
        "run-202606",
        period="202606",
        current=1,
        total=1,
        details={"status": "COMPLETED"},
    )
    publisher.failed("Fallo de prueba")

    output = stream.getvalue()
    assert "[01/02]" in output
    assert "preflight" in output
    assert "202606 COMPLETED" in output
    assert "Fallo de prueba" in output


def test_renderers_preserve_cli_information_contract() -> None:
    console, stream = _console()
    contract = ContractDetailViewModel(
        contract_id="licitacion_2025_02",
        name="Contrato",
        status="productive",
        supply_start="2026-01-01",
        supply_end="2026-12-31",
        path="config/contracts/licitacion_2025_02.toml",
        price_base_usd_mwh="98.699",
        pmme_usd_mwh="86.072",
        offer_points=(OfferPointViewModel("Z2", "ALTO JAHUEL", 220),),
        workflow={"calculation_methodology": "config/methodology.toml"},
    )
    render_contracts(
        console,
        (
            ContractSummaryViewModel(
                contract_id=contract.contract_id,
                name=contract.name,
                status=contract.status,
                supply_start=contract.supply_start,
                supply_end=contract.supply_end,
                path=contract.path,
            ),
        ),
    )
    render_contract(console, contract)

    plan = WorkflowPlanViewModel(
        contract_id=contract.contract_id,
        period="202606",
        from_stage="ma",
        to_stage="reportes",
        status="FAIL",
        passed=False,
        preflight_status="FAIL",
        preflight_checks=(
            PreflightCheckViewModel("workflow.inputs", "FAIL", "Falta insumo", None),
        ),
        stages=(
            WorkflowStagePlanViewModel(
                "preflight",
                "Preflight",
                "BLOCKED",
                "Falta insumo",
                ("missing.csv",),
                (),
            ),
        ),
    )
    render_plan(console, plan)

    workflow = WorkflowRunViewModel(
        run_id="run-test",
        contract_id=contract.contract_id,
        period="202606",
        status="PASS",
        exit_code=0,
        started_at_utc="start",
        finished_at_utc="finish",
        duration_seconds=1.5,
        dry_run=False,
        resume=False,
        force=False,
        stages=(WorkflowStageResultViewModel("ma", "SUCCESS", 1.5, "OK"),),
        error=None,
    )
    render_run(
        console,
        RunExecutionViewModel(
            mode="IMMUTABLE",
            workflow=workflow,
            plan=None,
            run_dir="C:/runs/run-test",
            manifest={"run_id": "run-test"},
            verification={"status": "PASS"},
            verification_status="PASS",
            calculation_status="COMPLETED",
            next_action="validate_economic",
        ),
    )

    output = stream.getvalue()
    for expected in (
        "Perfiles contractuales",
        "Contrato",
        "Plan FAIL",
        "workflow.inputs",
        "Corrida PASS",
        "Siguiente acción: validate_economic",
    ):
        assert expected in output


def test_renderers_cover_operational_results() -> None:
    console, stream = _console()
    entry = _run_entry()
    render_runs(console, "licitacion_2025_02", (entry,))
    render_run_detail(console, entry)
    render_alias(
        console,
        AliasIndexViewModel(
            "licitacion_2025_02",
            "202606",
            "2026-08-29T00:00:00+00:00",
            entry.run_id,
            entry.run_id,
            entry.run_id,
        ),
    )
    render_artifact(console, ArtifactLocationViewModel("package", "C:/package.zip"))
    render_range(
        console,
        RangeExecutionViewModel(
            "COMPLETED",
            "batch-test",
            "licitacion_2025_02",
            "202601",
            "202606",
            "C:/batch.json",
            ("202601", "202602"),
            (),
            (),
            "finalize_range",
        ),
    )
    render_performance(
        console,
        PerformanceAssessmentViewModel(
            "PASS",
            {"schema_version": "1.0.0", "assessment_id": "assessment-test"},
            "assessment-test",
            "licitacion_2025_02",
            "202606",
            entry.run_id,
            "budget-test",
            "manual",
            "now",
            (PerformanceCheckViewModel("duration", "PASS", "duration", 1.0, 10.0, "le", "s"),),
            "C:/assessment.json",
            "a" * 64,
            False,
        ),
    )
    finalized = FinalizeRunViewModel(
        "PASS",
        "licitacion_2025_02",
        "202606",
        entry.run_id,
        (FinalizationStepViewModel("verify", "PASS", "OK"),),
        "C:/publication",
        "C:/package.zip",
        "a" * 64,
        "C:/lifecycle.json",
        (),
        "completed",
    )
    render_finalize_run(console, finalized)
    render_finalize_range(
        console,
        FinalizeRangeViewModel(
            "PASS",
            "licitacion_2025_02",
            "202601",
            "202606",
            "batch-test",
            (finalized,),
            "C:/range.zip",
            "b" * 64,
            False,
        ),
    )
    render_doctor(
        console,
        DoctorViewModel(
            "WARNING",
            "licitacion_2025_02",
            "202606",
            (DoctorCheckViewModel("source.git", "WARNING", "Git sucio", None),),
        ),
    )
    render_workspace(
        console,
        WorkspaceViewModel(
            "C:/workspace",
            "C:/workspace/runs",
            "C:/workspace/packages",
            "C:/workspace/logs",
            "C:/workspace/exports",
            "MA_DVC_WORKSPACE",
            True,
        ),
    )
    render_configuration(
        console,
        ConfigurationViewModel(
            "WARNING",
            "licitacion_2025_02",
            "config/contracts/licitacion_2025_02.toml",
            (
                ConfigurationCheckViewModel(
                    "cpi.coverage",
                    "WARNING",
                    "Cobertura parcial",
                    None,
                ),
            ),
            {
                "price_base_usd_mwh": "98.699",
                "pmme_usd_mwh": "86.072",
                "latest_cpi_month": "202603",
                "latest_calculable_price_period": "202606",
            },
        ),
    )

    output = stream.getvalue()
    for expected in (
        "Corridas · licitacion_2025_02",
        "current actualizado",
        "Batch COMPLETED",
        "Performance PASS",
        "Finalización PASS",
        "Package de rango (CREADO)",
        "Doctor WARNING",
        "Workspace operacional",
        "Configuración WARNING",
    ):
        assert expected in output
