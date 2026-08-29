"""Ejecución secuencial, auditable y reanudable de rangos mensuales."""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .._version import __version_label__
from ..domain.batches import (
    BatchManifest,
    BatchPeriodRecord,
    BatchPeriodStatus,
    BatchStatus,
)
from ..domain.errors import DataContractError, ExecutionError
from ..domain.period import Period, parse_period
from ..domain.runs import SnapshotMode
from ..infrastructure.batch_repository import BatchRepository
from ..infrastructure.run_repository import RunRepository
from ..infrastructure.system_info import collect_git_metadata
from .project_configuration import ProjectConfiguration
from .run_catalog import RunCatalogService
from .run_service import ImmutableRunResult, ImmutableRunService

RangeProgressCallback = Callable[[str, str, str], None]


@dataclass(frozen=True, slots=True)
class RangeExecutionResult:
    """Resultado serializable de crear o reanudar un batch."""

    status: str
    batch_id: str
    contract_id: str
    start_period: str
    end_period: str
    manifest_path: str
    completed_periods: tuple[str, ...]
    failed_periods: tuple[str, ...]
    pending_periods: tuple[str, ...]
    next_action: str

    @property
    def passed(self) -> bool:
        return self.status == BatchStatus.COMPLETED.value

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def _periods_between(start: str | Period, end: str | Period) -> tuple[Period, ...]:
    first = parse_period(start)
    last = parse_period(end)
    if first > last:
        raise ValueError("El período inicial no puede ser posterior al final.")
    result: list[Period] = []
    current = first
    while current <= last:
        result.append(current)
        current = current.shift(1)
    return tuple(result)


def _batch_id(contract_id: str, start: Period, end: Period) -> str:
    now = datetime.now(UTC)
    entropy = uuid.uuid4().hex
    digest = hashlib.sha256(
        f"{contract_id}|{start.yyyymm}|{end.yyyymm}|{now.isoformat()}|{entropy}".encode()
    ).hexdigest()[:12]
    return f"batch-{start.yyyymm}-{end.yyyymm}-{now:%Y%m%dT%H%M%S%fZ}-{digest}"


class RangeExecutionService:
    """Ejecuta meses en orden y persiste un checkpoint después de cada transición."""

    def __init__(
        self,
        project: ProjectConfiguration,
        *,
        runs_root: Path | None = None,
        log_level: str = "INFO",
        capture_output: bool = False,
    ) -> None:
        self.project = project
        self.run_repository = RunRepository(project.repo_root, runs_root)
        self.batch_repository = BatchRepository(self.run_repository.runs_root)
        self.catalog = RunCatalogService(project, runs_root=self.run_repository.runs_root)
        self.log_level = log_level
        self.capture_output = capture_output

    def execute(
        self,
        start: str | Period,
        end: str | Period,
        *,
        resume: bool = False,
        batch_id: str | None = None,
        continue_on_error: bool = False,
        allow_dirty: bool = False,
        snapshot_mode: SnapshotMode = SnapshotMode.CONTENT_STORE,
        progress_callback: RangeProgressCallback | None = None,
    ) -> RangeExecutionResult:
        periods = _periods_between(start, end)
        manifest = self._select_manifest(
            periods,
            resume=resume,
            batch_id=batch_id,
            continue_on_error=continue_on_error,
            allow_dirty=allow_dirty,
            snapshot_mode=snapshot_mode,
        )

        if manifest.sealed:
            return self._result(manifest)

        for period in periods:
            checkpoint = manifest.record_for(period)
            if checkpoint.status == BatchPeriodStatus.COMPLETED:
                self._assert_completed_checkpoint(manifest, checkpoint)
                self._notify(progress_callback, period.yyyymm, "REUSED", checkpoint.run_id or "")
                continue

            manifest = self._replace_checkpoint(
                manifest,
                checkpoint.model_copy(
                    update={
                        "status": BatchPeriodStatus.RUNNING,
                        "attempts": checkpoint.attempts + 1,
                        "run_id": None,
                        "started_at_utc": _utc_now_iso(),
                        "finished_at_utc": None,
                        "reused": False,
                        "error": None,
                        "next_action": "wait",
                    }
                ),
                status=BatchStatus.RUNNING,
            )
            self._notify(progress_callback, period.yyyymm, "RUNNING", manifest.batch_id)

            try:
                run = self._execute_period(
                    period,
                    allow_dirty=allow_dirty,
                    snapshot_mode=snapshot_mode,
                )
                if not run.manifest.complete or not run.verification.passed:
                    raise DataContractError(
                        "La corrida mensual no quedó completa y verificada: "
                        f"status={run.manifest.status.value}, verification={run.verification.status}."
                    )
                completed = manifest.record_for(period).model_copy(
                    update={
                        "status": BatchPeriodStatus.COMPLETED,
                        "run_id": run.manifest.run_id,
                        "finished_at_utc": _utc_now_iso(),
                        "error": None,
                        "next_action": "finalize",
                    }
                )
                manifest = self._replace_checkpoint(
                    manifest,
                    completed,
                    status=BatchStatus.RUNNING,
                )
                self._notify(progress_callback, period.yyyymm, "COMPLETED", run.manifest.run_id)
                try:
                    self.catalog.refresh_aliases(period)
                except (DataContractError, OSError, ValueError) as exc:
                    self._notify(progress_callback, period.yyyymm, "WARNING", str(exc))
            except Exception as exc:
                failed = manifest.record_for(period).model_copy(
                    update={
                        "status": BatchPeriodStatus.FAILED,
                        "finished_at_utc": _utc_now_iso(),
                        "error": str(exc),
                        "next_action": "resume_batch",
                    }
                )
                manifest = self._replace_checkpoint(
                    manifest,
                    failed,
                    status=self._intermediate_status(manifest, failed),
                )
                self._notify(progress_callback, period.yyyymm, "FAILED", str(exc))
                if not continue_on_error:
                    break

        manifest = self._finish(manifest)
        return self._result(manifest)

    def _select_manifest(
        self,
        periods: tuple[Period, ...],
        *,
        resume: bool,
        batch_id: str | None,
        continue_on_error: bool,
        allow_dirty: bool,
        snapshot_mode: SnapshotMode,
    ) -> BatchManifest:
        contract_id = self.project.contract.contract_id
        if resume:
            existing = (
                self.batch_repository.load(contract_id, batch_id)
                if batch_id is not None
                else self.batch_repository.latest_for_range(
                    contract_id,
                    periods[0].yyyymm,
                    periods[-1].yyyymm,
                    resumable_only=True,
                )
            )
            if existing is None:
                raise FileNotFoundError("No existe un batch reanudable para el rango solicitado.")
            if (
                existing.start_period != periods[0].yyyymm
                or existing.end_period != periods[-1].yyyymm
            ):
                raise DataContractError("El batch no corresponde al rango solicitado.")
            if existing.sealed:
                return existing
            if existing.allow_dirty != allow_dirty or existing.snapshot_mode != snapshot_mode:
                raise ExecutionError(
                    "La reanudación debe conservar --allow-dirty y --snapshot-mode del batch."
                )
            if existing.continue_on_error != continue_on_error:
                existing = self._save(
                    existing,
                    existing.model_copy(
                        update={
                            "continue_on_error": continue_on_error,
                            "updated_at_utc": _utc_now_iso(),
                            "revision": existing.revision + 1,
                        }
                    ),
                )
            return existing

        if batch_id is not None:
            raise ValueError("--batch solo puede utilizarse junto con --resume.")
        git = collect_git_metadata(self.project.repo_root)
        created = _utc_now_iso()
        manifest = BatchManifest(
            batch_id=_batch_id(contract_id, periods[0], periods[-1]),
            contract_id=contract_id,
            start_period=periods[0].yyyymm,
            end_period=periods[-1].yyyymm,
            created_at_utc=created,
            updated_at_utc=created,
            status=BatchStatus.PLANNED,
            revision=0,
            sealed=False,
            continue_on_error=continue_on_error,
            snapshot_mode=snapshot_mode,
            allow_dirty=allow_dirty,
            application_version=__version_label__,
            git_commit=git.commit,
            periods=tuple(BatchPeriodRecord(period=period.yyyymm) for period in periods),
        )
        self.batch_repository.create(manifest)
        return manifest

    def _replace_checkpoint(
        self,
        manifest: BatchManifest,
        replacement: BatchPeriodRecord,
        *,
        status: BatchStatus,
    ) -> BatchManifest:
        periods = tuple(
            replacement if item.period == replacement.period else item for item in manifest.periods
        )
        updated = manifest.model_copy(
            update={
                "periods": periods,
                "status": status,
                "updated_at_utc": _utc_now_iso(),
                "revision": manifest.revision + 1,
                "sealed": False,
            }
        )
        return self._save(manifest, updated)

    def _finish(self, manifest: BatchManifest) -> BatchManifest:
        statuses = {item.status for item in manifest.periods}
        if statuses == {BatchPeriodStatus.COMPLETED}:
            status = BatchStatus.COMPLETED
            sealed = True
        elif BatchPeriodStatus.COMPLETED in statuses:
            status = BatchStatus.PARTIAL
            sealed = False
        elif BatchPeriodStatus.FAILED in statuses:
            status = BatchStatus.FAILED
            sealed = False
        else:
            status = BatchStatus.PLANNED
            sealed = False
        if manifest.status == status and manifest.sealed == sealed:
            return manifest
        updated = manifest.model_copy(
            update={
                "status": status,
                "sealed": sealed,
                "updated_at_utc": _utc_now_iso(),
                "revision": manifest.revision + 1,
            }
        )
        return self._save(manifest, updated)

    def _save(self, previous: BatchManifest, updated: BatchManifest) -> BatchManifest:
        self.batch_repository.save(updated, expected_revision=previous.revision)
        return updated

    def _execute_period(
        self,
        period: Period,
        *,
        allow_dirty: bool,
        snapshot_mode: SnapshotMode,
    ) -> ImmutableRunResult:
        return ImmutableRunService(
            self.project,
            period,
            runs_root=self.run_repository.runs_root,
            log_level=self.log_level,
            capture_output=self.capture_output,
        ).execute(
            allow_dirty=allow_dirty,
            snapshot_mode=snapshot_mode,
        )

    def _assert_completed_checkpoint(
        self,
        manifest: BatchManifest,
        checkpoint: BatchPeriodRecord,
    ) -> None:
        if checkpoint.run_id is None:
            raise DataContractError("Checkpoint COMPLETED sin run_id.")
        run_dir = self.run_repository.resolve_run(
            manifest.contract_id,
            checkpoint.period,
            checkpoint.run_id,
        )
        run = self.run_repository.load_manifest(run_dir)
        verification = self.run_repository.verify_run(run_dir)
        if not run.complete or not run.sealed or not verification.passed:
            raise DataContractError(
                f"El checkpoint {checkpoint.period} ya no referencia una corrida completa y válida."
            )

    @staticmethod
    def _intermediate_status(
        manifest: BatchManifest,
        replacement: BatchPeriodRecord,
    ) -> BatchStatus:
        completed = any(
            item.status == BatchPeriodStatus.COMPLETED and item.period != replacement.period
            for item in manifest.periods
        )
        return BatchStatus.PARTIAL if completed else BatchStatus.FAILED

    @staticmethod
    def _notify(
        callback: RangeProgressCallback | None,
        period: str,
        status: str,
        detail: str,
    ) -> None:
        if callback is not None:
            callback(period, status, detail)

    def _result(self, manifest: BatchManifest) -> RangeExecutionResult:
        completed = tuple(
            item.period for item in manifest.periods if item.status == BatchPeriodStatus.COMPLETED
        )
        failed = tuple(
            item.period for item in manifest.periods if item.status == BatchPeriodStatus.FAILED
        )
        pending = tuple(
            item.period
            for item in manifest.periods
            if item.status in {BatchPeriodStatus.PENDING, BatchPeriodStatus.RUNNING}
        )
        if manifest.status == BatchStatus.COMPLETED:
            next_action = (
                f"ma-dvc finalize range {manifest.start_period} {manifest.end_period} "
                f"--batch {manifest.batch_id}"
            )
        else:
            next_action = (
                f"ma-dvc run-range {manifest.start_period} {manifest.end_period} "
                f"--resume --batch {manifest.batch_id}"
            )
        manifest_path = self.batch_repository.manifest_path(
            manifest.contract_id, manifest.batch_id
        ).as_posix()
        return RangeExecutionResult(
            status=manifest.status.value,
            batch_id=manifest.batch_id,
            contract_id=manifest.contract_id,
            start_period=manifest.start_period,
            end_period=manifest.end_period,
            manifest_path=manifest_path,
            completed_periods=completed,
            failed_periods=failed,
            pending_periods=pending,
            next_action=next_action,
        )


__all__ = ["RangeExecutionResult", "RangeExecutionService", "RangeProgressCallback"]
