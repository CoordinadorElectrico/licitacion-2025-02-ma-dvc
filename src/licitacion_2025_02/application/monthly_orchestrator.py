"""Planificación y ejecución del flujo mensual completo MA/DVC."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Any

from .._version import __version_label__
from ..domain.errors import (
    MonthlyControlError,
    OutputConflictError,
    PreflightError,
    WorkflowStageError,
)
from ..domain.period import Period, parse_period
from ..domain.workflow import (
    EXIT_CONTROLS_FAILED,
    EXIT_EXECUTION_FAILED,
    EXIT_INTERRUPTED,
    EXIT_OUTPUT_CONFLICT,
    EXIT_PREFLIGHT_FAILED,
    EXIT_SUCCESS,
    WORKFLOW_ORDER,
    ExecutionStatus,
    ExitCode,
    InternalAction,
    PlanStatus,
    StageDefinition,
    StageExecution,
    StagePlan,
    WorkflowStage,
)
from ..infrastructure.config import write_json_atomic
from ..infrastructure.process_runner import ProcessRunner
from ..infrastructure.workflow_cache import WorkflowCache
from .monthly_controls import MonthlyControlReport, run_monthly_controls
from .monthly_workflow import MonthlyWorkflowBuilder
from .preflight import PreflightReport, run_preflight
from .project_configuration import ProjectConfiguration
from .run_context import RunContext, utc_now_iso

type StageProgressCallback = Callable[[int, int, StageDefinition], None]


@dataclass(frozen=True, slots=True)
class WorkflowPlan:
    """Plan completo antes de ejecutar el período."""

    contract_id: str
    period: str
    from_stage: str
    to_stage: str
    status: str
    preflight: PreflightReport
    stages: tuple[StagePlan, ...]

    @property
    def passed(self) -> bool:
        return self.preflight.passed and all(
            stage.status != PlanStatus.BLOCKED for stage in self.stages
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract_id": self.contract_id,
            "period": self.period,
            "from_stage": self.from_stage,
            "to_stage": self.to_stage,
            "status": self.status,
            "preflight": self.preflight.to_dict(),
            "stages": [stage.to_dict() for stage in self.stages],
        }


@dataclass(frozen=True, slots=True)
class WorkflowRunReport:
    """Informe final de una ejecución o dry-run."""

    run_id: str
    contract_id: str
    period: str
    status: str
    exit_code: ExitCode
    started_at_utc: str
    finished_at_utc: str
    duration_seconds: float
    dry_run: bool
    resume: bool
    force: bool
    stages: tuple[StageExecution, ...]
    error: str | None = None

    @property
    def succeeded(self) -> bool:
        return self.exit_code == EXIT_SUCCESS

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0.0",
            "run_id": self.run_id,
            "contract_id": self.contract_id,
            "period": self.period,
            "status": self.status,
            "exit_code": self.exit_code,
            "started_at_utc": self.started_at_utc,
            "finished_at_utc": self.finished_at_utc,
            "duration_seconds": self.duration_seconds,
            "dry_run": self.dry_run,
            "resume": self.resume,
            "force": self.force,
            "stages": [stage.to_dict() for stage in self.stages],
            "error": self.error,
        }


class MonthlyOrchestrator:
    """Orquesta el período mediante un grafo estable de dependencias."""

    def __init__(
        self,
        project: ProjectConfiguration,
        period: str | Period,
        *,
        log_level: str = "INFO",
        capture_output: bool = False,
        cache_base_dir: Path | None = None,
        log_dir: Path | None = None,
        execution_report_path: Path | None = None,
        run_context: RunContext | None = None,
    ) -> None:
        self.project = project
        self.period = parse_period(period)
        self.builder = MonthlyWorkflowBuilder(
            project,
            self.period,
            log_level=log_level,
        )
        self.definitions = self.builder.definitions()
        self.definition_by_stage = {definition.stage: definition for definition in self.definitions}
        self.cache = WorkflowCache(
            project.repo_root,
            project.contract.contract_id,
            self.period.yyyymm,
            base_dir=cache_base_dir,
        )
        self.runner = ProcessRunner(
            project.repo_root,
            capture_output=capture_output,
            log_dir=log_dir,
        )
        self.execution_report_path = (
            execution_report_path.resolve() if execution_report_path is not None else None
        )
        self.run_context = run_context

    def select(
        self,
        from_stage: WorkflowStage | str | None = None,
        to_stage: WorkflowStage | str | None = None,
    ) -> tuple[StageDefinition, ...]:
        start = WorkflowStage.MA if from_stage is None else WorkflowStage(str(from_stage))
        end = WorkflowStage.REPORTS if to_stage is None else WorkflowStage(str(to_stage))
        start_index = WORKFLOW_ORDER.index(start)
        end_index = WORKFLOW_ORDER.index(end)
        if start_index > end_index:
            raise ValueError(f"--from {start.value} no puede ubicarse después de --to {end.value}.")
        selected_stages = list(WORKFLOW_ORDER[start_index : end_index + 1])
        if WorkflowStage.PREFLIGHT not in selected_stages:
            selected_stages.insert(0, WorkflowStage.PREFLIGHT)
        return tuple(self.definition_by_stage[stage] for stage in selected_stages)

    def plan(
        self,
        *,
        from_stage: WorkflowStage | str | None = None,
        to_stage: WorkflowStage | str | None = None,
    ) -> WorkflowPlan:
        selected = self.select(from_stage, to_stage)
        preflight = run_preflight(self.project, self.period, selected)
        produced: set[Path] = set()
        stages: list[StagePlan] = []

        for definition in selected:
            if definition.stage == WorkflowStage.PREFLIGHT:
                status = PlanStatus.READY if preflight.passed else PlanStatus.BLOCKED
                stages.append(
                    StagePlan(
                        stage=definition.stage,
                        title=definition.title,
                        status=status,
                        reason=(
                            "Preflight aprobado."
                            if preflight.passed
                            else "Preflight con controles FAIL."
                        ),
                        missing_inputs=(),
                        existing_outputs=(),
                        cache_signature=None,
                    )
                )
                continue

            missing = self._display_paths(
                tuple(
                    path
                    for path in definition.inputs
                    if not path.is_file() and path.resolve() not in produced
                )
            )
            existing_outputs = self._display_paths(
                tuple(path for path in definition.outputs if path.is_file())
            )
            signature = None if missing else self.cache.compute_signature(definition)
            if missing:
                status = PlanStatus.BLOCKED
                reason = "Faltan insumos o dependencias no producidas en el rango."
            elif self.cache.validate(definition, signature):
                status = PlanStatus.CACHED
                reason = "Entradas y salidas coinciden con la firma cacheada."
            elif existing_outputs:
                status = PlanStatus.STALE
                reason = "Existen salidas, pero no corresponden a una caché válida."
            else:
                status = PlanStatus.READY
                reason = "La etapa está lista para ejecutarse."
            stages.append(
                StagePlan(
                    stage=definition.stage,
                    title=definition.title,
                    status=status,
                    reason=reason,
                    missing_inputs=missing,
                    existing_outputs=existing_outputs,
                    cache_signature=signature,
                )
            )
            produced.update(path.resolve() for path in definition.outputs)

        overall = (
            "PASS"
            if preflight.passed and all(stage.status != PlanStatus.BLOCKED for stage in stages)
            else "FAIL"
        )
        first = selected[1].stage if len(selected) > 1 else WorkflowStage.PREFLIGHT
        last = selected[-1].stage
        return WorkflowPlan(
            contract_id=self.project.contract.contract_id,
            period=self.period.yyyymm,
            from_stage=first.value,
            to_stage=last.value,
            status=overall,
            preflight=preflight,
            stages=tuple(stages),
        )

    def run(
        self,
        *,
        from_stage: WorkflowStage | str | None = None,
        to_stage: WorkflowStage | str | None = None,
        dry_run: bool = False,
        resume: bool = False,
        force: bool = False,
        defer_controls: bool = False,
        progress_callback: StageProgressCallback | None = None,
    ) -> WorkflowRunReport:
        if resume and force:
            raise ValueError("--resume y --force no pueden utilizarse simultáneamente.")

        started_clock = perf_counter()
        context = self.run_context or RunContext.create(
            self.period,
            project_root=self.project.repo_root,
            application_version=__version_label__,
        )
        started_at = context.started_at_utc
        selected = self.select(from_stage, to_stage)
        plan = self.plan(from_stage=from_stage, to_stage=to_stage)
        executions: list[StageExecution] = []
        exit_code: ExitCode = EXIT_SUCCESS
        error: str | None = None
        current_definition: StageDefinition | None = None
        current_started_at: str | None = None
        current_started_clock: float | None = None

        try:
            if not plan.preflight.passed:
                raise PreflightError("El preflight contiene controles FAIL.")

            if not dry_run and not resume and not force:
                conflicts = [
                    path
                    for definition in selected
                    if definition.stage != WorkflowStage.PREFLIGHT
                    for path in definition.outputs
                    if path.exists()
                ]
                if conflicts:
                    displayed = list(self._display_paths(tuple(conflicts[:10])))
                    raise OutputConflictError(
                        "Existen salidas previas. Use --resume para omitir caché válida "
                        f"o --force para recalcular. Ejemplos: {displayed}."
                    )

            total_stages = len(selected)
            for stage_index, definition in enumerate(selected, start=1):
                current_definition = definition
                current_started_at = utc_now_iso()
                current_started_clock = perf_counter()
                stage_started = current_started_at
                stage_clock = current_started_clock
                if progress_callback is not None:
                    progress_callback(stage_index, total_stages, definition)
                if definition.stage == WorkflowStage.PREFLIGHT:
                    executions.append(
                        StageExecution(
                            stage=definition.stage,
                            title=definition.title,
                            status=(
                                ExecutionStatus.DRY_RUN if dry_run else ExecutionStatus.SUCCESS
                            ),
                            started_at_utc=stage_started,
                            finished_at_utc=utc_now_iso(),
                            duration_seconds=perf_counter() - stage_clock,
                            return_code=0,
                            message=f"Preflight {plan.preflight.status}.",
                            outputs=(),
                        )
                    )
                    current_definition = None
                    continue

                if defer_controls and definition.stage == WorkflowStage.CONTROLS:
                    executions.append(
                        StageExecution(
                            stage=definition.stage,
                            title=definition.title,
                            status=ExecutionStatus.SKIPPED,
                            started_at_utc=stage_started,
                            finished_at_utc=utc_now_iso(),
                            duration_seconds=perf_counter() - stage_clock,
                            return_code=0,
                            message="Controles diferidos al sellado de la corrida inmutable.",
                            outputs=(),
                        )
                    )
                    current_definition = None
                    continue

                signature = self.cache.compute_signature(definition)
                cached = self.cache.validate(definition, signature)
                if resume and cached:
                    executions.append(
                        StageExecution(
                            stage=definition.stage,
                            title=definition.title,
                            status=ExecutionStatus.SKIPPED,
                            started_at_utc=stage_started,
                            finished_at_utc=utc_now_iso(),
                            duration_seconds=perf_counter() - stage_clock,
                            return_code=0,
                            message="Etapa omitida por caché válida.",
                            outputs=self._display_paths(definition.outputs),
                        )
                    )
                    current_definition = None
                    continue

                if dry_run:
                    executions.append(
                        StageExecution(
                            stage=definition.stage,
                            title=definition.title,
                            status=ExecutionStatus.DRY_RUN,
                            started_at_utc=stage_started,
                            finished_at_utc=utc_now_iso(),
                            duration_seconds=perf_counter() - stage_clock,
                            return_code=None,
                            message="Planificada; no se ejecutó ningún comando.",
                            outputs=self._display_paths(definition.outputs),
                        )
                    )
                    current_definition = None
                    continue

                for command in definition.commands:
                    self.runner.run(command)
                message = self._run_internal_action(definition)
                missing_outputs = [path for path in definition.outputs if not path.is_file()]
                if missing_outputs:
                    raise WorkflowStageError(
                        f"La etapa {definition.stage.value} terminó sin producir: "
                        f"{self._display_paths(tuple(missing_outputs))}."
                    )
                completed_at = utc_now_iso()
                if definition.cacheable and signature is not None:
                    self.cache.write(
                        definition,
                        signature,
                        completed_at_utc=completed_at,
                    )
                executions.append(
                    StageExecution(
                        stage=definition.stage,
                        title=definition.title,
                        status=ExecutionStatus.SUCCESS,
                        started_at_utc=stage_started,
                        finished_at_utc=completed_at,
                        duration_seconds=perf_counter() - stage_clock,
                        return_code=0,
                        message=message,
                        outputs=self._display_paths(definition.outputs),
                    )
                )
                current_definition = None

        except KeyboardInterrupt:
            exit_code = EXIT_INTERRUPTED
            error = "Ejecución interrumpida por el operador."
        except PreflightError as exc:
            exit_code = EXIT_PREFLIGHT_FAILED
            error = str(exc)
        except OutputConflictError as exc:
            exit_code = EXIT_OUTPUT_CONFLICT
            error = str(exc)
        except MonthlyControlError as exc:
            exit_code = EXIT_CONTROLS_FAILED
            error = str(exc)
        except (WorkflowStageError, OSError, ValueError) as exc:
            exit_code = EXIT_EXECUTION_FAILED
            error = str(exc)

        if current_definition is not None and error is not None:
            started = current_started_at or started_at
            duration = (
                perf_counter() - current_started_clock if current_started_clock is not None else 0.0
            )
            executions.append(
                StageExecution(
                    stage=current_definition.stage,
                    title=current_definition.title,
                    status=ExecutionStatus.FAILED,
                    started_at_utc=started,
                    finished_at_utc=utc_now_iso(),
                    duration_seconds=duration,
                    return_code=None,
                    message=error,
                    outputs=self._display_paths(current_definition.outputs),
                )
            )

        finished_at = utc_now_iso()
        status = "SUCCESS" if exit_code == EXIT_SUCCESS else "FAIL"
        report = WorkflowRunReport(
            run_id=context.run_id,
            contract_id=self.project.contract.contract_id,
            period=self.period.yyyymm,
            status=status,
            exit_code=exit_code,
            started_at_utc=started_at,
            finished_at_utc=finished_at,
            duration_seconds=perf_counter() - started_clock,
            dry_run=dry_run,
            resume=resume,
            force=force,
            stages=tuple(executions),
            error=error,
        )
        output_path = self.execution_report_path or (
            self.project.repo_root
            / ".ma-dvc"
            / "executions"
            / self.project.contract.contract_id
            / self.period.yyyymm
            / f"{context.run_id}.json"
        )
        write_json_atomic(output_path, report.to_dict())
        return report

    def _run_internal_action(self, definition: StageDefinition) -> str:
        if definition.internal_action is None:
            return "Etapa ejecutada correctamente."
        if definition.internal_action == InternalAction.CONTROLS:
            report: MonthlyControlReport = run_monthly_controls(
                self.project,
                self.period,
                self.builder.paths,
            )
            if not report.passed:
                raise MonthlyControlError(f"Los controles mensuales terminaron en {report.status}.")
            return f"Controles mensuales {report.status}."
        if definition.internal_action == InternalAction.REPORT_INVENTORY:
            required = (
                self.builder.paths.ma_workbook,
                self.builder.paths.ma_workbook_manifest,
                self.builder.paths.dvc_workbook,
                self.builder.paths.dvc_manifest,
            )
            missing = [path for path in required if not path.is_file()]
            if missing:
                raise WorkflowStageError(
                    "El inventario final de reportes está incompleto: "
                    f"{self._display_paths(tuple(missing))}."
                )
            return "Reportes MA y DVC disponibles."
        return "Acción interna completada."

    def _display_paths(self, paths: tuple[Path, ...]) -> tuple[str, ...]:
        return tuple(
            path.resolve().relative_to(self.project.repo_root).as_posix()
            if path.resolve().is_relative_to(self.project.repo_root)
            else path.resolve().as_posix()
            for path in paths
        )


__all__ = [
    "MonthlyOrchestrator",
    "StageProgressCallback",
    "WorkflowPlan",
    "WorkflowRunReport",
]
