"""Pruebas de la fachada compartida sin depender de Typer ni Flet."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

import licitacion_2025_02.application.app_facade as facade_module
from licitacion_2025_02.application.app_facade import (
    AppFacade,
    ArtifactRequest,
    DoctorRequest,
    FinalizeRangeRequest,
    FinalizeRunRequest,
    PerformanceRequest,
    PlanRequest,
    RunListRequest,
    RunRangeRequest,
    RunRequest,
    RunSelectionRequest,
)
from licitacion_2025_02.application.doctor import DoctorCheck, DoctorReport
from licitacion_2025_02.application.events import EventCollector, EventKind
from licitacion_2025_02.application.finalization import (
    FinalizationStep,
    FinalizeRangeResult,
    FinalizeRunResult,
)
from licitacion_2025_02.application.lifecycle_service import StoredLifecycleRecord
from licitacion_2025_02.application.monthly_orchestrator import (
    WorkflowPlan,
    WorkflowRunReport,
)
from licitacion_2025_02.application.preflight import PreflightCheck, PreflightReport
from licitacion_2025_02.application.range_service import RangeExecutionResult
from licitacion_2025_02.application.run_catalog import RunArtifacts, RunCatalogEntry
from licitacion_2025_02.domain.batches import RunAliasIndex
from licitacion_2025_02.domain.lifecycle import (
    PerformanceAssessmentCheck,
    PerformanceAssessmentRecord,
    PerformanceAssessmentStatus,
)
from licitacion_2025_02.domain.workflow import (
    ExecutionStatus,
    PlanStatus,
    StageDefinition,
    StageExecution,
    StagePlan,
    WorkflowStage,
)

ROOT = Path(__file__).resolve().parents[3]


def _facade(tmp_path: Path, collector: EventCollector | None = None) -> AppFacade:
    return AppFacade(
        ROOT,
        runs_root=tmp_path / "runs",
        package_root=tmp_path / "packages",
        workspace_root=tmp_path / "workspace",
        event_sink=collector,
    )


def _definition() -> StageDefinition:
    return StageDefinition(
        stage=WorkflowStage.PREFLIGHT,
        title="Preflight",
        description="Validación inicial",
        commands=(),
        inputs=(),
        outputs=(),
        signature_inputs=(),
        cacheable=False,
    )


def _plan(status: str = "PASS") -> WorkflowPlan:
    passed = status == "PASS"
    preflight = PreflightReport(
        contract_id="licitacion_2025_02",
        period="202606",
        status="PASS" if passed else "FAIL",
        checks=(
            PreflightCheck(
                check_id="workflow.inputs",
                status="PASS" if passed else "FAIL",
                message="Insumos disponibles" if passed else "Falta un insumo",
            ),
        ),
    )
    return WorkflowPlan(
        contract_id="licitacion_2025_02",
        period="202606",
        from_stage="ma",
        to_stage="reportes",
        status=status,
        preflight=preflight,
        stages=(
            StagePlan(
                stage=WorkflowStage.PREFLIGHT,
                title="Preflight",
                status=PlanStatus.READY if passed else PlanStatus.BLOCKED,
                reason="Listo" if passed else "Bloqueado",
                missing_inputs=() if passed else ("missing.csv",),
                existing_outputs=(),
                cache_signature=None,
            ),
        ),
    )


def _report(exit_code: int = 0) -> WorkflowRunReport:
    return WorkflowRunReport(
        run_id="202606-run-test",
        contract_id="licitacion_2025_02",
        period="202606",
        status="PASS" if exit_code == 0 else "FAIL",
        exit_code=cast(Any, exit_code),
        started_at_utc="2026-08-29T00:00:00+00:00",
        finished_at_utc="2026-08-29T00:00:01+00:00",
        duration_seconds=1.0,
        dry_run=False,
        resume=False,
        force=False,
        stages=(
            StageExecution(
                stage=WorkflowStage.PREFLIGHT,
                title="Preflight",
                status=ExecutionStatus.SUCCESS,
                started_at_utc="2026-08-29T00:00:00+00:00",
                finished_at_utc="2026-08-29T00:00:01+00:00",
                duration_seconds=1.0,
                return_code=0,
                message="Preflight PASS.",
                outputs=(),
            ),
        ),
    )


def test_facade_exposes_shell_contract_configuration_workspace_and_empty_catalog(
    tmp_path: Path,
) -> None:
    facade = _facade(tmp_path)

    assert facade.shell().navigation.primary[0].route == "/"
    assert facade.list_contracts()[0].contract_id == "licitacion_2025_02"
    assert facade.contract_detail().offer_points[0].zone == "Z2"
    assert facade.configuration().status == "WARNING"
    assert facade.workspace().root == (tmp_path / "workspace").resolve().as_posix()
    assert facade.list_runs(RunListRequest(period="202606")) == ()


def test_facade_plans_and_runs_transient_with_structured_events(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    collector = EventCollector()

    class FakeOrchestrator:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs

        def plan(self, **kwargs: object) -> WorkflowPlan:
            del kwargs
            return _plan()

        def run(self, **kwargs: object) -> WorkflowRunReport:
            callback = cast(Any, kwargs["progress_callback"])
            callback(1, 1, _definition())
            return _report()

    monkeypatch.setattr(facade_module, "MonthlyOrchestrator", FakeOrchestrator)
    facade = _facade(tmp_path, collector)

    plan = facade.plan(PlanRequest("2026-06"))
    run = facade.run(RunRequest("2026-06", dry_run=True))

    assert plan.passed
    assert run.mode == "TRANSIENT"
    assert run.exit_code == 0
    assert any(event.kind is EventKind.STAGE_STARTED for event in collector.events)
    assert any(event.kind is EventKind.STAGE_FINISHED for event in collector.events)


def test_facade_runs_immutable_and_maps_verification(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = SimpleNamespace(
        complete=True,
        status=SimpleNamespace(value="COMPLETED"),
        model_dump=lambda **kwargs: {"run_id": "202606-run-test", "complete": True},
    )
    verification = SimpleNamespace(
        passed=True,
        model_dump=lambda **kwargs: {"status": "PASS", "errors": []},
    )
    result = SimpleNamespace(
        run_dir=tmp_path / "runs" / "202606-run-test",
        manifest=manifest,
        workflow_report=_report(),
        verification=verification,
    )

    class FakeRunService:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs

        def execute(self, **kwargs: object) -> object:
            callback = cast(Any, kwargs["progress_callback"])
            callback(1, 1, _definition())
            return result

    monkeypatch.setattr(facade_module, "ImmutableRunService", FakeRunService)

    view = _facade(tmp_path).run(RunRequest("202606"))

    assert view.mode == "IMMUTABLE"
    assert view.verification_status == "PASS"
    assert view.next_action == "validate_economic"
    assert view.cli_payload()["manifest"]["run_id"] == "202606-run-test"


def test_facade_maps_range_progress_and_failure_incident(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    collector = EventCollector()

    class FakeRangeService:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs

        def execute(self, *args: object, **kwargs: object) -> RangeExecutionResult:
            del args
            callback = cast(Any, kwargs["progress_callback"])
            callback("202601", "COMPLETED", "run-01")
            callback("202602", "COMPLETED", "run-02")
            return RangeExecutionResult(
                status="COMPLETED",
                batch_id="batch-test",
                contract_id="licitacion_2025_02",
                start_period="202601",
                end_period="202602",
                manifest_path="C:/runs/_batches/batch-test.json",
                completed_periods=("202601", "202602"),
                failed_periods=(),
                pending_periods=(),
                next_action="finalize_range",
            )

    monkeypatch.setattr(facade_module, "RangeExecutionService", FakeRangeService)
    view = _facade(tmp_path, collector).run_range(RunRangeRequest("202601", "202602"))

    assert view.passed
    progress = [event for event in collector.events if event.kind is EventKind.PROGRESS]
    assert [event.current for event in progress] == [1, 2]
    assert progress[-1].progress == 1.0

    class FailedOrchestrator:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs

        def plan(self, **kwargs: object) -> WorkflowPlan:
            del kwargs
            raise RuntimeError("[RUN-001] Fallo controlado.\nAcción: revisar insumos")

    monkeypatch.setattr(facade_module, "MonthlyOrchestrator", FailedOrchestrator)
    with pytest.raises(RuntimeError, match="Fallo controlado"):
        _facade(tmp_path, collector).plan(PlanRequest("202606"))
    assert collector.events[-1].kind is EventKind.INCIDENT
    assert collector.events[-1].details is not None
    assert collector.events[-1].details["code"] == "RUN-001"


def test_facade_maps_catalog_alias_and_artifact_operations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    entry = RunCatalogEntry(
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
        duration_seconds=10.0,
        next_action="completed",
        aliases=("latest", "current", "published"),
        artifacts=RunArtifacts(
            run_dir="C:/runs/run-test",
            manifest="C:/runs/run-test/run_manifest.json",
            technical_report=None,
            dvc_summary=None,
            cne_summary=None,
            publication_dir="C:/publications/run-test",
            package="C:/packages/run-test.zip",
        ),
    )
    index = RunAliasIndex(
        contract_id="licitacion_2025_02",
        period="202606",
        updated_at_utc="2026-08-29T00:00:00+00:00",
        latest=entry.run_id,
        current=entry.run_id,
        published=entry.run_id,
    )

    class FakeCatalog:
        def list_entries(self, *args: object, **kwargs: object) -> tuple[RunCatalogEntry, ...]:
            del args, kwargs
            return (entry,)

        def show(self, *args: object) -> RunCatalogEntry:
            del args
            return entry

        def use(self, *args: object) -> RunAliasIndex:
            del args
            return index

        def artifact_path(self, *args: object) -> Path:
            del args
            return Path("C:/packages/run-test.zip")

    facade = _facade(tmp_path)
    monkeypatch.setattr(facade, "_catalog", lambda: FakeCatalog())

    assert facade.list_runs()[0].published
    assert facade.show_run(RunSelectionRequest("202606", "current")).run_id == entry.run_id
    assert facade.select_current(RunSelectionRequest("202606", "latest")).current == entry.run_id
    assert facade.locate_artifact(ArtifactRequest("202606", "current", "package")).artifact == (
        "package"
    )


def test_facade_maps_performance_finalization_and_doctor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    digest = "a" * 64
    performance = PerformanceAssessmentRecord(
        assessment_id="performance-test",
        contract_id="licitacion_2025_02",
        period="202606",
        run_id="run-test",
        generated_at_utc="2026-08-29T00:00:00+00:00",
        operator="Alvaro Arteaga",
        reason="test",
        run_manifest_sha256=digest,
        metrics_sha256=digest,
        budget_id="budget-test",
        budget_sha256=digest,
        status=PerformanceAssessmentStatus.PASS,
        enforcement="publish",
        checks=(
            PerformanceAssessmentCheck(
                rule_id="duration",
                status="PASS",
                metric_path="duration_seconds",
                observed=1.0,
                threshold=10.0,
                operator="le",
                unit="seconds",
            ),
        ),
        input_fingerprint_sha256=digest,
    )

    class FakeLifecycle:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs

        def assess_performance(self, *args: object, **kwargs: object) -> object:
            del args, kwargs
            return StoredLifecycleRecord(
                performance,
                tmp_path / "performance.json",
                digest,
                reused=False,
            )

        def snapshot(self, *args: object, **kwargs: object) -> object:
            del args, kwargs
            return SimpleNamespace()

    monthly = FinalizeRunResult(
        status="PASS",
        contract_id="licitacion_2025_02",
        period="202606",
        run_id="run-test",
        steps=(FinalizationStep("verify_run", "PASS", "Verificado"),),
        publication_path="C:/published",
        package_path="C:/package.zip",
        package_sha256=digest,
        lifecycle_manifest_path="C:/lifecycle.json",
        blockers=(),
        next_action="completed",
    )
    ranged = FinalizeRangeResult(
        status="PASS",
        contract_id="licitacion_2025_02",
        start_period="202601",
        end_period="202606",
        batch_id="batch-test",
        results=(monthly,),
        range_package_path="C:/range.zip",
        range_package_sha256=digest,
        range_package_reused=False,
    )

    class FakeFinalization:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs

        def finalize_run(self, *args: object) -> FinalizeRunResult:
            del args
            return monthly

        def finalize_range(self, *args: object, **kwargs: object) -> FinalizeRangeResult:
            del args, kwargs
            return ranged

    monkeypatch.setattr(facade_module, "LifecycleService", FakeLifecycle)
    monkeypatch.setattr(facade_module, "FinalizationService", FakeFinalization)
    monkeypatch.setattr(
        facade_module,
        "run_doctor",
        lambda *args, **kwargs: DoctorReport(
            status="WARNING",
            contract_id="licitacion_2025_02",
            period="202606",
            checks=(DoctorCheck("source.git", "WARNING", "Git sucio"),),
        ),
    )
    facade = _facade(tmp_path)

    assessed = facade.assess_performance(PerformanceRequest("202606", "run-test"))
    finalized = facade.finalize_run(FinalizeRunRequest("202606", "run-test"))
    range_result = facade.finalize_range(FinalizeRangeRequest("202601", "202606"))
    doctor = facade.doctor(DoctorRequest("202606"))

    assert assessed.passed
    assert finalized.package_path == "C:/package.zip"
    assert range_result.range_package_path == "C:/range.zip"
    assert doctor.status == "WARNING"


def test_facade_maps_input_inventory_and_import(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        facade_module,
        "operational_input_inventory",
        lambda root, period: {
            "status": "PASS",
            "period": "202607",
            "root": Path(root).as_posix(),
            "items": [
                {
                    "key": "cmg_15min",
                    "label": "CMg",
                    "destination": "data/raw/202607/cmg/cmg2607.csv",
                    "path": "C:/runtime/data/raw/202607/cmg/cmg2607.csv",
                    "extensions": ["csv"],
                    "category": "Mensual",
                    "required": True,
                    "exists": True,
                    "size_bytes": 10,
                    "sha256": "a" * 64,
                }
            ],
            "missing": [],
            "ready": True,
            "next_action": "Ejecutar preflight",
        },
    )
    monkeypatch.setattr(
        facade_module,
        "import_operational_input",
        lambda *args, **kwargs: SimpleNamespace(
            key="cmg_15min",
            source="C:/source.csv",
            destination="C:/runtime/cmg.csv",
            mode="COPY",
            size_bytes=10,
            sha256="a" * 64,
        ),
    )
    monkeypatch.setattr(
        facade_module,
        "sync_operational_inputs",
        lambda *args, **kwargs: SimpleNamespace(
            to_dict=lambda: {
                "status": "PASS",
                "imported": [{"key": "cmg_15min"}],
                "reused": [],
                "missing": [],
            }
        ),
    )

    facade = _facade(tmp_path)
    inventory = facade.input_inventory(facade_module.InputInventoryRequest("2026-07"))
    imported = facade.import_input(
        facade_module.InputImportRequest(
            period="2026-07",
            key="cmg_15min",
            source="C:/source.csv",
        )
    )
    synced = facade.sync_inputs(
        facade_module.InputSyncRequest(
            source_root=tmp_path / "source",
            start_period="2026-01",
            end_period="2026-07",
        )
    )

    assert inventory.ready
    assert inventory.items[0].key == "cmg_15min"
    assert imported.mode == "COPY"
    assert imported.inventory.ready
    assert synced["status"] == "PASS"
