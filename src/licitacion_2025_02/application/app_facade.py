"""Fachada tipada y neutral de presentación para CLI y GUI."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .._version import __version__, __version_label__
from ..domain.period import Period, parse_period
from ..domain.runs import SnapshotMode
from ..domain.workflow import StageDefinition, WorkflowStage
from ..infrastructure.system_info import collect_git_metadata
from ..infrastructure.workspace import (
    WORKSPACE_ENV,
    default_package_root,
    default_runs_root,
    resolve_workspace,
)
from .configuration_validation import validate_project_configuration
from .contract_selection import ContractCatalog, ContractProfile
from .doctor import run_doctor
from .events import (
    EventKind,
    EventPublisher,
    EventSeverity,
    EventSink,
)
from .finalization import FinalizationService, FinalizeRangeResult, FinalizeRunResult
from .input_intake import import_input as import_operational_input
from .input_intake import inventory as operational_input_inventory
from .input_intake import sync_inputs as sync_operational_inputs
from .lifecycle_service import LifecycleService
from .monthly_orchestrator import MonthlyOrchestrator, WorkflowPlan, WorkflowRunReport
from .project_configuration import ProjectConfiguration, load_project_configuration
from .range_service import RangeExecutionResult, RangeExecutionService
from .reference_input_validation import assert_reference_inputs_ready
from .run_catalog import RunCatalogEntry, RunCatalogService
from .run_service import ImmutableRunResult, ImmutableRunService
from .view_models import (
    AliasIndexViewModel,
    ApplicationShellViewModel,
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
    IncidentViewModel,
    InputImportViewModel,
    InputInventoryViewModel,
    InputRequirementViewModel,
    NavigationViewModel,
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

APPLICATION_NAME = "ma-dvc"
APPLICATION_TITLE = "MA/DVC · Licitaciones de Suministro"


@dataclass(frozen=True, slots=True)
class InputInventoryRequest:
    period: str


@dataclass(frozen=True, slots=True)
class InputImportRequest:
    period: str
    key: str
    source: str
    replace: bool = False


@dataclass(frozen=True, slots=True)
class InputSyncRequest:
    source_root: Path
    start_period: str
    end_period: str
    replace: bool = False


@dataclass(frozen=True, slots=True)
class PlanRequest:
    period: str
    from_stage: WorkflowStage | None = None
    to_stage: WorkflowStage | None = None
    capture_output: bool = False


@dataclass(frozen=True, slots=True)
class RunRequest:
    period: str
    from_stage: WorkflowStage | None = None
    to_stage: WorkflowStage | None = None
    dry_run: bool = False
    resume: bool = False
    force: bool = False
    parent_run_id: str | None = None
    snapshot_mode: SnapshotMode = SnapshotMode.CONTENT_STORE
    allow_dirty: bool = False
    in_place: bool = False
    log_level: str = "INFO"
    capture_output: bool = False


@dataclass(frozen=True, slots=True)
class RunRangeRequest:
    start_period: str
    end_period: str
    resume: bool = False
    batch_id: str | None = None
    continue_on_error: bool = False
    snapshot_mode: SnapshotMode = SnapshotMode.CONTENT_STORE
    allow_dirty: bool = False
    log_level: str = "INFO"
    capture_output: bool = False


@dataclass(frozen=True, slots=True)
class RunListRequest:
    period: str | None = None
    start_period: str | None = None
    end_period: str | None = None


@dataclass(frozen=True, slots=True)
class RunSelectionRequest:
    period: str
    selector: str


@dataclass(frozen=True, slots=True)
class ArtifactRequest:
    period: str
    selector: str = "current"
    artifact: str = "folder"


@dataclass(frozen=True, slots=True)
class PerformanceRequest:
    period: str
    run_id: str
    reason: str = "manual_reevaluation"
    reuse_equivalent: bool = False


@dataclass(frozen=True, slots=True)
class FinalizeRunRequest:
    period: str
    run_id: str


@dataclass(frozen=True, slots=True)
class FinalizeRangeRequest:
    start_period: str
    end_period: str
    continue_on_error: bool = False
    batch_id: str | None = None


@dataclass(frozen=True, slots=True)
class DoctorRequest:
    period: str
    minimum_free_gib: float = 10.0


class AppFacade:
    """Único punto de entrada para casos de uso consumidos por presentaciones."""

    def __init__(
        self,
        root: Path | None = None,
        *,
        contract: str | Path | None = None,
        runs_root: Path | None = None,
        package_root: Path | None = None,
        workspace_root: Path | None = None,
        event_sink: EventSink | None = None,
    ) -> None:
        self.catalog = ContractCatalog.discover(root or Path.cwd())
        contract_path = self.catalog.resolve(contract)
        self.project = load_project_configuration(
            self.catalog.repo_root,
            contract_path=contract_path,
        )
        self._runs_root = runs_root
        self._package_root = package_root
        self._workspace_root = workspace_root
        self._event_sink = event_sink

    @property
    def runs_root(self) -> Path:
        return default_runs_root(self.project.repo_root, self._runs_root)

    @property
    def package_root(self) -> Path:
        return default_package_root(self.project.repo_root, self._package_root)

    @property
    def contract_id(self) -> str:
        return self.project.contract.contract_id

    def replace_event_sink(self, event_sink: EventSink | None) -> EventSink | None:
        # Permite que la GUI conecte eventos sin ejecutar la CLI.
        previous = self._event_sink
        self._event_sink = event_sink
        return previous

    def shell(self) -> ApplicationShellViewModel:
        return ApplicationShellViewModel(
            application=APPLICATION_NAME,
            title=APPLICATION_TITLE,
            version=__version_label__,
            package_version=__version__,
            navigation=NavigationViewModel.product_default(),
        )

    def about(self) -> dict[str, object]:
        # Entrega versión, provenance y workspace para la pantalla Acerca de.
        git = collect_git_metadata(self.project.repo_root)
        workspace = self.workspace()
        return {
            "application": APPLICATION_NAME,
            "title": APPLICATION_TITLE,
            "version": __version_label__,
            "package_version": __version__,
            "contract_id": self.contract_id,
            "project_root": self.project.repo_root.as_posix(),
            "workspace_root": workspace.root,
            "git_available": git.available,
            "git_commit": git.commit,
            "git_short_commit": git.short_commit,
            "git_branch": git.branch,
            "git_dirty": git.dirty,
        }

    def list_contracts(self) -> tuple[ContractSummaryViewModel, ...]:
        return tuple(
            _contract_summary(profile, self.catalog.repo_root) for profile in self.catalog.profiles
        )

    def contract_detail(self, selector: str | Path | None = None) -> ContractDetailViewModel:
        profile = self.catalog.profile(selector)
        project = load_project_configuration(self.catalog.repo_root, contract_path=profile.path)
        return _contract_detail(profile, project, self.catalog.repo_root)

    def configuration(self) -> ConfigurationViewModel:
        publisher = self._publisher("configuration.check")
        publisher.started("Validando configuración contractual.")
        try:
            report = validate_project_configuration(
                self.project.repo_root,
                contract_path=self.project.contract_path,
            )
        except Exception as exc:
            self._emit_failure(publisher, exc)
            raise
        view = ConfigurationViewModel(
            status=report.status,
            contract_id=report.contract_id,
            contract_path=report.contract_path,
            checks=tuple(
                ConfigurationCheckViewModel(
                    check_id=check.check_id,
                    status=check.status,
                    message=check.message,
                    details=_configuration_details(self.project, check.check_id, check.details),
                )
                for check in report.checks
            ),
            summary=report.summary,
        )
        publisher.finished(
            f"Configuración {view.status}.",
            severity=_status_severity(view.status),
            details={"contract_id": view.contract_id},
        )
        return view

    def input_inventory(self, request: InputInventoryRequest) -> InputInventoryViewModel:
        report = operational_input_inventory(self.project.repo_root, request.period)
        return _input_inventory_view(report)

    def import_input(self, request: InputImportRequest) -> InputImportViewModel:
        result = import_operational_input(
            self.project.repo_root,
            request.period,
            request.key,
            Path(request.source),
            replace=request.replace,
        )
        inventory_view = self.input_inventory(InputInventoryRequest(period=request.period))
        return InputImportViewModel(
            status="PASS",
            period=parse_period(request.period).yyyymm,
            key=result.key,
            source=result.source,
            destination=result.destination,
            mode=result.mode,
            size_bytes=result.size_bytes,
            sha256=result.sha256,
            inventory=inventory_view,
        )

    def sync_inputs(self, request: InputSyncRequest) -> dict[str, object]:
        report = sync_operational_inputs(
            self.project.repo_root,
            request.source_root,
            request.start_period,
            request.end_period,
            replace=request.replace,
        )
        return report.to_dict()

    def plan(self, request: PlanRequest) -> WorkflowPlanViewModel:
        parsed = parse_period(request.period)
        publisher = self._publisher("workflow.plan")
        publisher.started("Preparando plan mensual.", period=parsed.yyyymm)
        try:
            assert_reference_inputs_ready(self.project, parsed)
            plan = MonthlyOrchestrator(
                self.project,
                parsed,
                capture_output=request.capture_output,
            ).plan(from_stage=request.from_stage, to_stage=request.to_stage)
        except Exception as exc:
            self._emit_failure(publisher, exc, period=parsed.yyyymm)
            raise
        view = _plan_view(plan)
        publisher.finished(
            f"Plan {view.status}.",
            severity=_status_severity(view.status),
            period=view.period,
            details={"from_stage": view.from_stage, "to_stage": view.to_stage},
        )
        return view

    def run(self, request: RunRequest) -> RunExecutionViewModel:
        parsed = parse_period(request.period)
        publisher = self._publisher("workflow.run")
        publisher.started("Iniciando ejecución mensual.", period=parsed.yyyymm)

        def progress(index: int, total: int, definition: StageDefinition) -> None:
            publisher.emit(
                EventKind.STAGE_STARTED,
                f"{definition.title} · {definition.description}",
                period=parsed.yyyymm,
                stage=definition.stage.value,
                current=index,
                total=total,
                details={"title": definition.title, "description": definition.description},
            )

        try:
            assert_reference_inputs_ready(self.project, parsed)
            if request.dry_run or request.in_place:
                orchestrator = MonthlyOrchestrator(
                    self.project,
                    parsed,
                    log_level=request.log_level,
                    capture_output=request.capture_output,
                )
                plan = orchestrator.plan(
                    from_stage=request.from_stage,
                    to_stage=request.to_stage,
                )
                report = orchestrator.run(
                    from_stage=request.from_stage,
                    to_stage=request.to_stage,
                    dry_run=request.dry_run,
                    resume=request.resume,
                    force=request.force,
                    progress_callback=progress,
                )
                view = RunExecutionViewModel(
                    mode="TRANSIENT",
                    workflow=_workflow_run_view(report),
                    plan=_plan_view(plan),
                    run_dir=None,
                    manifest=None,
                    verification=None,
                    verification_status=None,
                    calculation_status=report.status,
                    next_action=("completed" if report.succeeded else "inspect_failure"),
                )
            else:
                result = ImmutableRunService(
                    self.project,
                    parsed,
                    runs_root=self.runs_root,
                    log_level=request.log_level,
                    capture_output=request.capture_output,
                ).execute(
                    from_stage=request.from_stage,
                    to_stage=request.to_stage,
                    resume=request.resume,
                    force=request.force,
                    allow_dirty=request.allow_dirty,
                    snapshot_mode=request.snapshot_mode,
                    parent_run_id=request.parent_run_id,
                    progress_callback=progress,
                )
                view = _immutable_run_view(result)
        except Exception as exc:
            self._emit_failure(publisher, exc, period=parsed.yyyymm)
            raise

        for stage in view.workflow.stages:
            publisher.emit(
                EventKind.STAGE_FINISHED,
                stage.message,
                severity=_status_severity(stage.status),
                period=view.workflow.period,
                run_id=view.workflow.run_id,
                stage=stage.stage,
                details={"duration_seconds": stage.duration_seconds, "status": stage.status},
            )
        publisher.finished(
            f"Ejecución {view.calculation_status}.",
            severity=(EventSeverity.SUCCESS if view.passed else EventSeverity.ERROR),
            period=view.workflow.period,
            run_id=view.workflow.run_id,
            details={"next_action": view.next_action, "exit_code": view.exit_code},
        )
        return view

    def run_range(self, request: RunRangeRequest) -> RangeExecutionViewModel:
        first = parse_period(request.start_period)
        last = parse_period(request.end_period)
        period_positions = _period_positions(first, last)
        publisher = self._publisher("workflow.run_range")
        publisher.started(
            "Iniciando ejecución secuencial del rango.",
            period=f"{first.yyyymm}-{last.yyyymm}",
            batch_id=request.batch_id,
        )

        def progress(period: str, status: str, detail: str) -> None:
            publisher.emit(
                EventKind.PROGRESS,
                detail,
                severity=_status_severity(status),
                period=period,
                batch_id=request.batch_id,
                current=period_positions[period],
                total=len(period_positions),
                details={"status": status},
            )

        try:
            for period in period_positions:
                assert_reference_inputs_ready(self.project, period)
            result = RangeExecutionService(
                self.project,
                runs_root=self.runs_root,
                log_level=request.log_level,
                capture_output=request.capture_output,
            ).execute(
                first,
                last,
                resume=request.resume,
                batch_id=request.batch_id,
                continue_on_error=request.continue_on_error,
                allow_dirty=request.allow_dirty,
                snapshot_mode=request.snapshot_mode,
                progress_callback=progress,
            )
        except Exception as exc:
            self._emit_failure(
                publisher,
                exc,
                period=f"{first.yyyymm}-{last.yyyymm}",
                batch_id=request.batch_id,
            )
            raise
        view = _range_view(result)
        publisher.finished(
            f"Rango {view.status}.",
            severity=(EventSeverity.SUCCESS if view.passed else EventSeverity.ERROR),
            period=f"{view.start_period}-{view.end_period}",
            batch_id=view.batch_id,
            details={"next_action": view.next_action},
        )
        return view

    def list_runs(
        self,
        request: RunListRequest | None = None,
    ) -> tuple[RunCatalogEntryViewModel, ...]:
        selection = request or RunListRequest()
        entries = self._catalog().list_entries(
            selection.period,
            start=selection.start_period,
            end=selection.end_period,
        )
        return tuple(_catalog_entry_view(entry) for entry in entries)

    def show_run(self, request: RunSelectionRequest) -> RunCatalogEntryViewModel:
        return _catalog_entry_view(self._catalog().show(request.period, request.selector))

    def select_current(self, request: RunSelectionRequest) -> AliasIndexViewModel:
        index = self._catalog().use(request.period, request.selector)
        return AliasIndexViewModel(
            contract_id=index.contract_id,
            period=index.period,
            updated_at_utc=index.updated_at_utc,
            latest=index.latest,
            current=index.current,
            published=index.published,
        )

    def locate_artifact(self, request: ArtifactRequest) -> ArtifactLocationViewModel:
        path = self._catalog().artifact_path(
            request.period,
            request.selector,
            request.artifact,
        )
        return ArtifactLocationViewModel(artifact=request.artifact, path=path.as_posix())

    def assess_performance(self, request: PerformanceRequest) -> PerformanceAssessmentViewModel:
        parsed = parse_period(request.period)
        publisher = self._publisher("performance.assess")
        publisher.started(
            "Evaluando métricas selladas.",
            period=parsed.yyyymm,
            run_id=request.run_id,
        )
        try:
            lifecycle = LifecycleService(
                self.project,
                runs_root=self.runs_root,
            )
            stored = lifecycle.assess_performance(
                parsed.yyyymm,
                request.run_id,
                reason=request.reason,
                reuse_equivalent=request.reuse_equivalent,
            )
            lifecycle.snapshot(parsed.yyyymm, request.run_id, reuse_equivalent=True)
        except Exception as exc:
            self._emit_failure(
                publisher,
                exc,
                period=parsed.yyyymm,
                run_id=request.run_id,
            )
            raise
        record = stored.record
        view = PerformanceAssessmentViewModel(
            status=record.status.value,
            record=record.model_dump(mode="json"),
            assessment_id=record.assessment_id,
            contract_id=record.contract_id,
            period=record.period,
            run_id=record.run_id,
            budget_id=record.budget_id,
            reason=record.reason,
            generated_at_utc=record.generated_at_utc,
            checks=tuple(
                PerformanceCheckViewModel(
                    rule_id=check.rule_id,
                    status=check.status,
                    metric_path=check.metric_path,
                    observed=check.observed,
                    threshold=check.threshold,
                    operator=check.operator,
                    unit=check.unit,
                )
                for check in record.checks
            ),
            record_path=stored.path.as_posix(),
            sha256=stored.sha256,
            reused=stored.reused,
        )
        publisher.finished(
            f"Performance {view.status}.",
            severity=_status_severity(view.status),
            period=view.period,
            run_id=view.run_id,
            details={"assessment_id": view.assessment_id, "reused": view.reused},
        )
        return view

    def finalize_run(self, request: FinalizeRunRequest) -> FinalizeRunViewModel:
        parsed = parse_period(request.period)
        publisher = self._publisher("finalize.run")
        publisher.started(
            "Iniciando finalización guiada.",
            period=parsed.yyyymm,
            run_id=request.run_id,
        )
        try:
            result = FinalizationService(
                self.project,
                runs_root=self.runs_root,
                package_root=self.package_root,
            ).finalize_run(parsed, request.run_id)
        except Exception as exc:
            self._emit_failure(
                publisher,
                exc,
                period=parsed.yyyymm,
                run_id=request.run_id,
            )
            raise
        view = _finalize_run_view(result)
        for step in view.steps:
            publisher.emit(
                EventKind.STAGE_FINISHED,
                step.detail,
                severity=_status_severity(step.status),
                period=view.period,
                run_id=view.run_id,
                stage=step.step,
                details={"status": step.status},
            )
        publisher.finished(
            f"Finalización {view.status}.",
            severity=(EventSeverity.SUCCESS if view.passed else EventSeverity.ERROR),
            period=view.period,
            run_id=view.run_id,
            details={"next_action": view.next_action},
        )
        return view

    def finalize_range(self, request: FinalizeRangeRequest) -> FinalizeRangeViewModel:
        first = parse_period(request.start_period)
        last = parse_period(request.end_period)
        publisher = self._publisher("finalize.range")
        publisher.started(
            "Iniciando finalización del rango.",
            period=f"{first.yyyymm}-{last.yyyymm}",
            batch_id=request.batch_id,
        )
        try:
            result = FinalizationService(
                self.project,
                runs_root=self.runs_root,
                package_root=self.package_root,
            ).finalize_range(
                first,
                last,
                continue_on_error=request.continue_on_error,
                batch_id=request.batch_id,
            )
        except Exception as exc:
            self._emit_failure(
                publisher,
                exc,
                period=f"{first.yyyymm}-{last.yyyymm}",
                batch_id=request.batch_id,
            )
            raise
        view = _finalize_range_view(result)
        publisher.finished(
            f"Finalización de rango {view.status}.",
            severity=(EventSeverity.SUCCESS if view.passed else EventSeverity.ERROR),
            period=f"{view.start_period}-{view.end_period}",
            batch_id=view.batch_id,
            details={"range_package_path": view.range_package_path},
        )
        return view

    def doctor(self, request: DoctorRequest) -> DoctorViewModel:
        report = run_doctor(
            self.project,
            request.period,
            runs_root=self.runs_root,
            package_root=self.package_root,
            minimum_free_gib=request.minimum_free_gib,
        )
        return DoctorViewModel(
            status=report.status,
            contract_id=report.contract_id,
            period=report.period,
            checks=tuple(
                DoctorCheckViewModel(
                    check_id=check.check_id,
                    status=check.status,
                    message=check.message,
                    details=check.details,
                )
                for check in report.checks
            ),
        )

    def workspace(self, *, prepare: bool = False) -> WorkspaceViewModel:
        return self.workspace_view(self._workspace_root, prepare=prepare)

    @staticmethod
    def workspace_view(
        workspace_root: Path | None = None,
        *,
        prepare: bool = False,
    ) -> WorkspaceViewModel:
        """Resuelve el workspace sin requerir un repositorio ni un contrato cargado."""

        layout = resolve_workspace(workspace_root)
        if prepare:
            layout = layout.prepare()
        directories = (
            layout.root,
            layout.runs,
            layout.packages,
            layout.logs,
            layout.exports,
        )
        values = layout.to_dict()
        return WorkspaceViewModel(
            root=values["root"],
            runs=values["runs"],
            packages=values["packages"],
            logs=values["logs"],
            exports=values["exports"],
            environment_variable=WORKSPACE_ENV,
            prepared=all(directory.is_dir() for directory in directories),
        )

    def _catalog(self) -> RunCatalogService:
        return RunCatalogService(
            self.project,
            runs_root=self.runs_root,
            package_root=self.package_root,
        )

    def _publisher(self, operation: str) -> EventPublisher:
        return EventPublisher(operation, self._event_sink)

    @staticmethod
    def _emit_failure(
        publisher: EventPublisher,
        exc: BaseException,
        *,
        period: str | None = None,
        run_id: str | None = None,
        batch_id: str | None = None,
    ) -> None:
        incident = IncidentViewModel.from_exception(exc)
        publisher.failed(
            incident.message,
            period=period,
            run_id=run_id,
            batch_id=batch_id,
            details=incident.to_dict(),
        )


def _configuration_details(
    project: ProjectConfiguration,
    check_id: str,
    details: Mapping[str, object] | None,
) -> dict[str, object] | None:
    """Enriquece advertencias CPI con un horizonte operacional legible."""

    if check_id != "cpi.supply_coverage":
        return None if details is None else dict(details)
    enriched: dict[str, object] = dict(details or {})
    candidates = (
        enriched.get("latest_cpi_period"),
        enriched.get("latest_observation_period"),
        enriched.get("latest_period"),
        enriched.get("available_through"),
    )
    latest_raw = next((value for value in candidates if value), None)
    if latest_raw is None:
        return enriched

    try:
        latest_cpi = parse_period(str(latest_raw))
    except ValueError:
        return enriched

    latest_calculable = latest_cpi.shift(project.contract.indexation.lag_months)
    enriched["latest_cpi_period"] = latest_cpi.yyyymm
    enriched["latest_calculable_period"] = latest_calculable.yyyymm
    enriched["first_unavailable_period"] = latest_calculable.shift(1).yyyymm
    return enriched


def _contract_summary(profile: ContractProfile, root: Path) -> ContractSummaryViewModel:
    payload = profile.to_dict(root=root)
    return ContractSummaryViewModel(
        contract_id=payload["contract_id"],
        name=payload["name"],
        status=payload["status"],
        supply_start=payload["supply_start"],
        supply_end=payload["supply_end"],
        path=payload["path"],
    )


def _contract_detail(
    profile: ContractProfile,
    project: ProjectConfiguration,
    root: Path,
) -> ContractDetailViewModel:
    payload = profile.to_dict(root=root)
    return ContractDetailViewModel(
        contract_id=payload["contract_id"],
        name=payload["name"],
        status=payload["status"],
        supply_start=payload["supply_start"],
        supply_end=payload["supply_end"],
        path=payload["path"],
        price_base_usd_mwh=str(project.contract.price_base_usd_mwh),
        pmme_usd_mwh=str(project.contract.ma.pmme_usd_mwh),
        offer_points=tuple(
            OfferPointViewModel(
                zone=point.zone.value,
                bar=point.official_bar_name,
                tension_kv=point.tension_kv,
            )
            for point in project.contract.offer_points
        ),
        workflow=project.contract.workflow.as_mapping(),
    )


def _input_inventory_view(report: dict[str, object]) -> InputInventoryViewModel:
    raw_items = report.get("items")
    items: list[InputRequirementViewModel] = []
    if isinstance(raw_items, list):
        for raw in raw_items:
            if not isinstance(raw, dict):
                continue
            extensions = raw.get("extensions")
            items.append(
                InputRequirementViewModel(
                    key=str(raw.get("key") or ""),
                    label=str(raw.get("label") or ""),
                    destination=str(raw.get("destination") or ""),
                    path=str(raw.get("path") or ""),
                    extensions=tuple(str(value) for value in extensions)
                    if isinstance(extensions, list)
                    else (),
                    category=str(raw.get("category") or ""),
                    required=bool(raw.get("required", True)),
                    exists=bool(raw.get("exists", False)),
                    size_bytes=int(raw["size_bytes"])
                    if isinstance(raw.get("size_bytes"), int)
                    else None,
                    sha256=str(raw["sha256"]) if raw.get("sha256") else None,
                )
            )
    missing = report.get("missing")
    return InputInventoryViewModel(
        status=str(report.get("status") or "BLOCKED"),
        period=str(report.get("period") or ""),
        root=str(report.get("root") or ""),
        items=tuple(items),
        missing=tuple(str(value) for value in missing) if isinstance(missing, list) else (),
        ready=bool(report.get("ready", False)),
        next_action=str(report.get("next_action") or "Importar insumos faltantes"),
    )


def _plan_view(plan: WorkflowPlan) -> WorkflowPlanViewModel:
    return WorkflowPlanViewModel(
        contract_id=plan.contract_id,
        period=plan.period,
        from_stage=plan.from_stage,
        to_stage=plan.to_stage,
        status=plan.status,
        passed=plan.passed,
        preflight_status=plan.preflight.status,
        preflight_checks=tuple(
            PreflightCheckViewModel(
                check_id=check.check_id,
                status=check.status,
                message=check.message,
                details=check.details,
            )
            for check in plan.preflight.checks
        ),
        stages=tuple(
            WorkflowStagePlanViewModel(
                stage=stage.stage.value,
                title=stage.title,
                status=stage.status.value,
                reason=stage.reason,
                missing_inputs=stage.missing_inputs,
                existing_outputs=stage.existing_outputs,
            )
            for stage in plan.stages
        ),
    )


def _workflow_run_view(report: WorkflowRunReport) -> WorkflowRunViewModel:
    return WorkflowRunViewModel(
        run_id=report.run_id,
        contract_id=report.contract_id,
        period=report.period,
        status=report.status,
        exit_code=report.exit_code,
        started_at_utc=report.started_at_utc,
        finished_at_utc=report.finished_at_utc,
        duration_seconds=report.duration_seconds,
        dry_run=report.dry_run,
        resume=report.resume,
        force=report.force,
        stages=tuple(
            WorkflowStageResultViewModel(
                stage=stage.stage.value,
                status=stage.status.value,
                duration_seconds=stage.duration_seconds,
                message=stage.message,
            )
            for stage in report.stages
        ),
        error=report.error,
    )


def _immutable_run_view(result: ImmutableRunResult) -> RunExecutionViewModel:
    verification = result.verification.model_dump(mode="json")
    status = str(verification["status"])
    complete = result.manifest.complete and result.verification.passed
    return RunExecutionViewModel(
        mode="IMMUTABLE",
        workflow=_workflow_run_view(result.workflow_report),
        plan=None,
        run_dir=result.run_dir.as_posix(),
        manifest=result.manifest.model_dump(mode="json"),
        verification=verification,
        verification_status=status,
        calculation_status=result.manifest.status.value,
        next_action=("validate_economic" if complete else "inspect_failure"),
    )


def _range_view(result: RangeExecutionResult) -> RangeExecutionViewModel:
    return RangeExecutionViewModel(
        status=result.status,
        batch_id=result.batch_id,
        contract_id=result.contract_id,
        start_period=result.start_period,
        end_period=result.end_period,
        manifest_path=result.manifest_path,
        completed_periods=result.completed_periods,
        failed_periods=result.failed_periods,
        pending_periods=result.pending_periods,
        next_action=result.next_action,
    )


def _catalog_entry_view(entry: RunCatalogEntry) -> RunCatalogEntryViewModel:
    artifacts = entry.artifacts
    return RunCatalogEntryViewModel(
        period=entry.period,
        finished_at_local=entry.finished_at_local,
        run_id=entry.run_id,
        short_run_id=entry.short_run_id,
        application_version=entry.application_version,
        git_commit=entry.git_commit,
        calculation_status=entry.calculation_status,
        economic_status=entry.economic_status,
        performance_status=entry.performance_status,
        eligibility_status=entry.eligibility_status,
        publicable=entry.publicable,
        published=entry.published,
        package_status=entry.package_status,
        dvc_total_usd=entry.dvc_total_usd,
        duration_seconds=entry.duration_seconds,
        next_action=entry.next_action,
        aliases=entry.aliases,
        artifacts=RunArtifactsViewModel(
            run_dir=artifacts.run_dir,
            manifest=artifacts.manifest,
            technical_report=artifacts.technical_report,
            dvc_summary=artifacts.dvc_summary,
            cne_summary=artifacts.cne_summary,
            publication_dir=artifacts.publication_dir,
            package=artifacts.package,
        ),
    )


def _finalize_run_view(result: FinalizeRunResult) -> FinalizeRunViewModel:
    return FinalizeRunViewModel(
        status=result.status,
        contract_id=result.contract_id,
        period=result.period,
        run_id=result.run_id,
        steps=tuple(
            FinalizationStepViewModel(step=step.step, status=step.status, detail=step.detail)
            for step in result.steps
        ),
        publication_path=result.publication_path,
        package_path=result.package_path,
        package_sha256=result.package_sha256,
        lifecycle_manifest_path=result.lifecycle_manifest_path,
        blockers=result.blockers,
        next_action=result.next_action,
    )


def _finalize_range_view(result: FinalizeRangeResult) -> FinalizeRangeViewModel:
    return FinalizeRangeViewModel(
        status=result.status,
        contract_id=result.contract_id,
        start_period=result.start_period,
        end_period=result.end_period,
        batch_id=result.batch_id,
        results=tuple(_finalize_run_view(item) for item in result.results),
        range_package_path=result.range_package_path,
        range_package_sha256=result.range_package_sha256,
        range_package_reused=result.range_package_reused,
    )


def _period_positions(first: Period, last: Period) -> dict[str, int]:
    positions: dict[str, int] = {}
    current = first
    index = 1
    while current <= last:
        positions[current.yyyymm] = index
        current = current.shift(1)
        index += 1
    return positions


def _status_severity(status: str) -> EventSeverity:
    normalized = status.upper()
    if normalized in {"PASS", "SUCCESS", "COMPLETED", "VERIFIED", "REUSED"}:
        return EventSeverity.SUCCESS
    if normalized in {"WARNING", "STALE", "DRY_RUN", "RUNNING", "PENDING", "SKIPPED"}:
        return EventSeverity.WARNING
    if normalized in {"FAIL", "FAILED", "BLOCKED", "INVALID"}:
        return EventSeverity.ERROR
    return EventSeverity.INFO


__all__ = [
    "APPLICATION_NAME",
    "APPLICATION_TITLE",
    "AppFacade",
    "ArtifactRequest",
    "DoctorRequest",
    "FinalizeRangeRequest",
    "FinalizeRunRequest",
    "InputImportRequest",
    "InputInventoryRequest",
    "InputSyncRequest",
    "PerformanceRequest",
    "PlanRequest",
    "RunListRequest",
    "RunRangeRequest",
    "RunRequest",
    "RunSelectionRequest",
]
