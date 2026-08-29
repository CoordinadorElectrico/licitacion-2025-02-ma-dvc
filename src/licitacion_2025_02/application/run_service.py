"""Servicio de ejecución mensual sobre corridas inmutables."""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Any

from .._version import __version_label__
from ..domain.artifacts import (
    DVCHourV2,
    DVCIntervalV2,
    EnergiaPuntoCompraIntervalV2,
    MAIntervalV2,
    RetiroAsignadoIntervalV2,
)
from ..domain.errors import DataContractError, ExecutionError
from ..domain.period import Period, parse_period
from ..domain.runs import (
    FileRole,
    RunFileRecord,
    RunLifecycle,
    RunLineage,
    RunManifest,
    RunOptions,
    RunStatus,
    SnapshotMode,
    VerificationReport,
)
from ..domain.workflow import WORKFLOW_ORDER, WorkflowStage
from ..infrastructure.config import write_json_atomic
from ..infrastructure.hashing import sha256_file
from ..infrastructure.run_repository import RunPaths, RunRepository
from ..infrastructure.system_info import collect_git_metadata, collect_runtime_metadata
from .formal_validation import ValidationRuntimeContext, run_formal_validation
from .monthly_orchestrator import (
    MonthlyOrchestrator,
    StageProgressCallback,
    WorkflowRunReport,
)
from .performance_gate import evaluate_performance_budget, load_performance_budget
from .performance_metrics import collect_performance_metrics
from .project_configuration import ProjectConfiguration, load_project_configuration
from .run_context import RunContext, utc_now_iso
from .run_workspace import (
    PreparedRunWorkspace,
    RunWorkspaceBuilder,
    combined_file_set_hash,
)


@dataclass(frozen=True, slots=True)
class ImmutableRunResult:
    """Resultado completo de ejecutar y sellar una corrida."""

    run_dir: Path
    manifest: RunManifest
    workflow_report: WorkflowRunReport
    verification: VerificationReport


class ImmutableRunService:
    """Crea una nueva corrida por intento y nunca modifica corridas previas."""

    def __init__(
        self,
        project: ProjectConfiguration,
        period: str | Period,
        *,
        runs_root: Path | None = None,
        log_level: str = "INFO",
        capture_output: bool = False,
    ) -> None:
        self.project = project
        self.period = parse_period(period)
        self.repository = RunRepository(project.repo_root, runs_root)
        self.log_level = log_level
        self.capture_output = capture_output

    def execute(
        self,
        *,
        from_stage: WorkflowStage | None = None,
        to_stage: WorkflowStage | None = None,
        resume: bool = False,
        force: bool = False,
        allow_dirty: bool = False,
        snapshot_mode: SnapshotMode = SnapshotMode.CONTENT_STORE,
        parent_run_id: str | None = None,
        progress_callback: StageProgressCallback | None = None,
    ) -> ImmutableRunResult:
        """Ejecuta y sella una corrida nueva, incluso si el workflow falla."""

        if resume and force:
            raise ValueError("--resume y --force no pueden utilizarse simultáneamente.")

        total_clock = perf_counter()
        git = collect_git_metadata(self.project.repo_root)
        if git.dirty and not allow_dirty:
            raise ExecutionError(
                "El repositorio contiene cambios pendientes. Confirme el código o use "
                "--allow-dirty para una corrida no publicable."
            )
        runtime, dependencies = collect_runtime_metadata()
        context = RunContext.create(
            self.period,
            project_root=self.project.repo_root,
            application_version=__version_label__,
            git_revision=git.short_commit,
        )

        parent_manifest: RunManifest | None = None
        parent_dir: Path | None = None
        selected_from = from_stage
        if resume or parent_run_id is not None:
            parent_dir = self._resolve_parent(parent_run_id)
            parent_manifest = self.repository.load_manifest(parent_dir)
            verification = self.repository.verify_run(parent_dir)
            if not verification.passed:
                raise DataContractError("La corrida padre no supera verificación.")
            if selected_from is None and resume:
                selected_from = self._resume_stage(parent_manifest)
            if selected_from is None:
                raise ValueError("Una corrida padre requiere --from o --resume.")

        start_stage = selected_from or WorkflowStage.MA
        end_stage = to_stage or WorkflowStage.REPORTS
        full_run = start_stage == WorkflowStage.MA and end_stage == WorkflowStage.REPORTS
        if start_stage != WorkflowStage.MA and parent_manifest is None:
            raise ExecutionError(
                "Una corrida parcial requiere --parent-run o --resume para declarar lineage."
            )

        snapshot_clock = perf_counter()
        try:
            workspace = RunWorkspaceBuilder(
                self.project,
                self.period,
                self.repository,
                snapshot_mode=snapshot_mode,
                log_level=self.log_level,
            ).prepare(context.run_id)
        except BaseException as exc:
            paths = self.repository.paths(
                self.project.contract.contract_id,
                self.period.yyyymm,
                context.run_id,
            )
            if paths.run_dir.is_dir() and not paths.manifest.exists():
                self.repository.fail_unsealed(
                    paths,
                    {
                        "schema_version": "1.0.0",
                        "run_id": context.run_id,
                        "status": "FAILED_PREPARATION",
                        "started_at_utc": context.started_at_utc,
                        "finished_at_utc": utc_now_iso(),
                        "error": str(exc),
                    },
                )
            raise
        snapshot_seconds = perf_counter() - snapshot_clock
        environment_records = self._write_environment(
            workspace.run_paths,
            git.model_dump(mode="json"),
            runtime.model_dump(mode="json"),
            dependencies,
        )

        lineage = RunLineage()
        if parent_manifest is not None and parent_dir is not None:
            self._validate_parent_compatibility(parent_manifest, workspace, git.commit)
            lineage = self._seed_parent(
                parent_dir,
                parent_manifest,
                workspace,
                start_stage,
            )

        options = RunOptions(
            from_stage=start_stage.value,
            to_stage=end_stage.value,
            full_run=full_run,
            dry_run=False,
            force=force,
            resume=resume,
            allow_dirty=allow_dirty,
            snapshot_mode=snapshot_mode,
            parent_run_id=(parent_manifest.run_id if parent_manifest is not None else None),
        )
        self.repository.write_state(
            workspace.run_paths,
            {
                "schema_version": "1.0.0",
                "run_id": context.run_id,
                "status": RunStatus.RUNNING.value,
                "started_at_utc": context.started_at_utc,
                "options": options.model_dump(mode="json"),
            },
        )

        orchestrator = MonthlyOrchestrator(
            workspace.effective_project,
            self.period,
            log_level=self.log_level,
            capture_output=self.capture_output,
            cache_base_dir=workspace.run_paths.internal,
            log_dir=workspace.run_paths.logs / "stages",
            execution_report_path=workspace.run_paths.logs / "workflow_report.json",
            run_context=context,
        )
        plan = orchestrator.plan(from_stage=start_stage, to_stage=end_stage)
        warnings = [check.message for check in plan.preflight.checks if check.status == "WARNING"]
        workflow_clock = perf_counter()
        report = orchestrator.run(
            from_stage=start_stage,
            to_stage=end_stage,
            force=force,
            defer_controls=True,
            progress_callback=progress_callback,
        )
        workflow_seconds = perf_counter() - workflow_clock
        success = report.succeeded
        complete = full_run and success
        stage_durations = {stage.stage.value: stage.duration_seconds for stage in report.stages}
        performance_payload = collect_performance_metrics(orchestrator.builder.paths)
        base_metrics: dict[str, Any] = {
            "workflow_duration_seconds": report.duration_seconds,
            "stage_durations_seconds": stage_durations,
            "performance": performance_payload,
        }
        budget_path = workspace.run_paths.effective / "config" / "performance" / "budgets.toml"
        performance_gate = evaluate_performance_budget(
            base_metrics,
            load_performance_budget(budget_path),
        )
        formal_report = None
        if success and full_run:
            formal_report = run_formal_validation(
                workspace.effective_project,
                self.period,
                orchestrator.builder.paths,
                run_id=context.run_id,
                runtime=ValidationRuntimeContext(
                    performance_gate=performance_gate.model_dump(mode="json"),
                    clean_run=git.available and not git.dirty,
                    preseal_integrity={
                        "status": "PASS",
                        "phase": "preseal",
                        "workspace": workspace.run_paths.run_dir.as_posix(),
                    },
                ),
                output_dir=workspace.run_paths.validation,
                portable_root=workspace.run_paths.run_dir,
            )
        # El manifest sellado describe exclusivamente el cálculo. La validez
        # económica, el rendimiento y la elegibilidad se registran después en
        # el lifecycle append-only, sin reabrir ni reescribir la corrida.
        publishable = False
        status = RunStatus.COMPLETED if success else RunStatus.FAILED
        if not git.available:
            warnings.append("Git no estuvo disponible; la corrida no puede publicarse.")
        if git.dirty:
            warnings.append("La corrida se ejecutó con un working tree dirty.")
        if snapshot_mode == SnapshotMode.REFERENCE:
            warnings.append("Los insumos quedaron referenciados; la corrida no es publicable.")
        if not full_run:
            warnings.append("La corrida es parcial y no puede publicarse.")
        if not performance_gate.passed:
            warnings.append(
                "La evaluación inicial de rendimiento quedó FAIL; puede reevaluarse "
                "sin recalcular MA/DVC mediante ma-dvc performance assess."
            )
        if full_run and formal_report is not None and formal_report.status.value != "PASS":
            warnings.append(
                "La validación formal inicial no quedó PASS; la decisión económica "
                "se emitirá como registro separado del lifecycle."
            )

        sealing_clock = perf_counter()
        records = (
            *workspace.file_records,
            *environment_records,
            *self.repository.records_for_tree(
                workspace.run_paths.run_dir,
                workspace.run_paths.intermediate,
                FileRole.INTERMEDIATE,
            ),
            *self.repository.records_for_tree(
                workspace.run_paths.run_dir,
                workspace.run_paths.outputs,
                FileRole.OUTPUT,
            ),
            *self.repository.records_for_tree(
                workspace.run_paths.run_dir,
                workspace.run_paths.logs,
                FileRole.LOG,
            ),
            *self.repository.records_for_tree(
                workspace.run_paths.run_dir,
                workspace.run_paths.validation,
                FileRole.VALIDATION,
            ),
        )
        source_records = tuple(record for record in records if record.role == FileRole.SOURCE)
        input_records = tuple(
            record for record in records if record.role in {FileRole.INPUT, FileRole.TEMPLATE}
        )
        output_records = tuple(
            record for record in records if record.role in {FileRole.OUTPUT, FileRole.VALIDATION}
        )
        metrics = {
            **base_metrics,
            "performance_gate": performance_gate.model_dump(mode="json"),
            "formal_validation": (
                None
                if formal_report is None
                else {
                    "status": formal_report.status.value,
                    "report_id": formal_report.report_id,
                    "policy_sha256": formal_report.policy_sha256,
                    "artifact_set_sha256": formal_report.artifact_set_sha256,
                    "duration_seconds": formal_report.duration_seconds,
                    "rows_scanned": formal_report.rows_scanned,
                    "rows_per_second": formal_report.rows_per_second,
                    "preseal_eligible": formal_report.decision.preseal_eligible,
                }
            ),
            "snapshot_seconds": snapshot_seconds,
            "workflow_seconds": workflow_seconds,
            "file_count": len(records),
            "total_recorded_bytes": sum(record.size_bytes for record in records),
        }
        sealing_seconds = perf_counter() - sealing_clock
        finished_at = utc_now_iso()
        manifest = RunManifest(
            run_id=context.run_id,
            contract_id=self.project.contract.contract_id,
            period=self.period.yyyymm,
            status=status,
            sealed=True,
            complete=complete,
            publishable=publishable,
            application_version=__version_label__,
            git=git,
            runtime=runtime,
            options=options,
            lifecycle=RunLifecycle(
                started_at_utc=context.started_at_utc,
                finished_at_utc=finished_at,
                duration_seconds=perf_counter() - total_clock,
                snapshot_seconds=snapshot_seconds,
                workflow_seconds=workflow_seconds,
                sealing_seconds=sealing_seconds,
            ),
            lineage=lineage,
            configuration_set_sha256=workspace.configuration_set_sha256,
            effective_configuration_set_sha256=(workspace.effective_configuration_set_sha256),
            source_set_sha256=combined_file_set_hash(source_records),
            template_sha256=workspace.template_sha256,
            input_set_sha256=combined_file_set_hash(input_records),
            output_set_sha256=combined_file_set_hash(output_records),
            schema_versions=self._schema_versions(),
            files=tuple(records),
            stages=tuple(stage.to_dict() for stage in report.stages),
            metrics=metrics,
            warnings=tuple(warnings),
            errors=(report.error,) if report.error else (),
        )
        self.repository.seal(workspace.run_paths, manifest)
        verification = self.repository.verify_run(workspace.run_paths.run_dir)
        return ImmutableRunResult(
            run_dir=workspace.run_paths.run_dir,
            manifest=manifest,
            workflow_report=report,
            verification=verification,
        )

    def _resolve_parent(self, run_id: str | None) -> Path:
        if run_id is not None:
            return self.repository.resolve_run(
                self.project.contract.contract_id,
                self.period.yyyymm,
                run_id,
            )
        latest = self.repository.latest_run(
            self.project.contract.contract_id,
            self.period.yyyymm,
        )
        if latest is None:
            raise FileNotFoundError("No existe una corrida previa para reanudar.")
        return latest

    @staticmethod
    def _resume_stage(manifest: RunManifest) -> WorkflowStage:
        for stage in manifest.stages:
            if str(stage.get("status")) == "FAILED":
                return WorkflowStage(str(stage["stage"]))
        raise ExecutionError("La corrida no registra una etapa FAILED reanudable.")

    def _validate_parent_compatibility(
        self,
        manifest: RunManifest,
        workspace: PreparedRunWorkspace,
        current_commit: str | None,
    ) -> None:
        if (
            manifest.contract_id != self.project.contract.contract_id
            or manifest.period != self.period.yyyymm
        ):
            raise DataContractError("La corrida padre pertenece a otro contrato o período.")
        if manifest.git.commit != current_commit:
            raise DataContractError("La corrida padre fue generada con otro commit Git.")
        if manifest.configuration_set_sha256 != workspace.configuration_set_sha256:
            raise DataContractError("La configuración fuente cambió respecto de la corrida padre.")
        current_inputs = {
            record.logical_path: record.sha256
            for record in workspace.file_records
            if record.role in {FileRole.INPUT, FileRole.TEMPLATE}
        }
        parent_inputs = {
            record.logical_path: record.sha256
            for record in manifest.files
            if record.role in {FileRole.INPUT, FileRole.TEMPLATE}
        }
        if current_inputs != parent_inputs:
            raise DataContractError("Los hashes de insumos difieren de la corrida padre.")

    def _seed_parent(
        self,
        parent_dir: Path,
        parent_manifest: RunManifest,
        workspace: PreparedRunWorkspace,
        start_stage: WorkflowStage,
    ) -> RunLineage:
        parent_contract = (
            parent_dir / "inputs" / "effective" / "config" / "contracts" / "contract.toml"
        )
        parent_project = load_project_configuration(
            self.project.repo_root,
            contract_path=parent_contract,
        )
        parent_orchestrator = MonthlyOrchestrator(parent_project, self.period)
        current_orchestrator = MonthlyOrchestrator(
            workspace.effective_project,
            self.period,
        )
        successful = {
            WorkflowStage(str(stage["stage"]))
            for stage in parent_manifest.stages
            if str(stage.get("status")) in {"SUCCESS", "SKIPPED"}
        }
        start_index = WORKFLOW_ORDER.index(start_stage)
        reused_stages: list[str] = []
        reused_files: list[str] = []
        for stage in WORKFLOW_ORDER[1:start_index]:
            if stage not in successful:
                raise DataContractError(f"La corrida padre no completó {stage.value}.")
            parent_definition = parent_orchestrator.definition_by_stage[stage]
            current_definition = current_orchestrator.definition_by_stage[stage]
            if len(parent_definition.outputs) != len(current_definition.outputs):
                raise DataContractError(f"Cambió el contrato de salidas de {stage.value}.")
            for source, destination in zip(
                parent_definition.outputs,
                current_definition.outputs,
                strict=True,
            ):
                if not source.is_file():
                    raise FileNotFoundError(f"Falta artefacto reutilizable: {source}")
                destination.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.link(source, destination)
                except OSError:
                    shutil.copyfile(source, destination)
                if sha256_file(source) != sha256_file(destination):
                    raise DataContractError(f"Falló la reutilización de {destination}.")
                reused_files.append(destination.relative_to(workspace.run_paths.run_dir).as_posix())
            reused_stages.append(stage.value)
        return RunLineage(
            parent_run_id=parent_manifest.run_id,
            reused_stages=tuple(reused_stages),
            reused_files=tuple(reused_files),
        )

    @staticmethod
    def _copy_validation(
        workspace: PreparedRunWorkspace,
        orchestrator: MonthlyOrchestrator,
    ) -> None:
        source = orchestrator.builder.paths.controls_report
        if not source.is_file():
            return
        destination = workspace.run_paths.validation / source.name
        if destination.exists():
            return
        try:
            os.link(source, destination)
        except OSError:
            shutil.copyfile(source, destination)

    @staticmethod
    def _write_environment(
        run_paths: RunPaths,
        git: dict[str, Any],
        runtime: dict[str, Any],
        dependencies: tuple[str, ...],
    ) -> tuple[RunFileRecord, ...]:
        environment_dir = run_paths.inputs / "environment"
        environment_dir.mkdir(parents=True, exist_ok=True)
        git_path = environment_dir / "git.json"
        runtime_path = environment_dir / "runtime.json"
        dependencies_path = environment_dir / "dependencies.txt"
        write_json_atomic(git_path, git)
        write_json_atomic(runtime_path, runtime)
        dependencies_path.write_text(
            "\n".join(dependencies) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        records: list[RunFileRecord] = []
        for path in (git_path, runtime_path, dependencies_path):
            relative = path.relative_to(run_paths.run_dir).as_posix()
            records.append(
                RunFileRecord(
                    role=FileRole.ENVIRONMENT,
                    logical_path=relative,
                    stored_path=relative,
                    size_bytes=path.stat().st_size,
                    sha256=sha256_file(path),
                    snapshot_mode=SnapshotMode.CONTENT_STORE,
                )
            )
        return tuple(records)

    @staticmethod
    def _schema_versions() -> dict[str, str]:
        return {
            "run_manifest": "1.0.0",
            "publication_manifest": "1.0.0",
            "verification_report": "1.0.0",
            "validation_report": "1.0.0",
            MAIntervalV2.schema_id: "2.0.0",
            RetiroAsignadoIntervalV2.schema_id: "2.0.0",
            EnergiaPuntoCompraIntervalV2.schema_id: "2.0.0",
            DVCIntervalV2.schema_id: "2.0.0",
            DVCHourV2.schema_id: "2.0.0",
        }


__all__ = ["ImmutableRunResult", "ImmutableRunService"]
