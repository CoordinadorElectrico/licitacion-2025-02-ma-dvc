"""Finalización guiada e idempotente de corridas MA/DVC."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

from ..domain.batches import BatchPeriodStatus
from ..domain.errors import DataContractError
from ..domain.lifecycle import PublicationEligibilityStatus
from ..domain.period import Period, parse_period
from ..infrastructure.batch_repository import BatchRepository
from ..infrastructure.run_repository import RunRepository
from .lifecycle_service import LifecycleService
from .official_package import OfficialPackageResult, build_official_package
from .project_configuration import ProjectConfiguration
from .publication import publish_run
from .range_package import RangePackageService
from .run_catalog import RunCatalogService


@dataclass(frozen=True, slots=True)
class FinalizationStep:
    """Resultado legible de una etapa de finalización."""

    step: str
    status: Literal["PASS", "BLOCKED", "REUSED"]
    detail: str


@dataclass(frozen=True, slots=True)
class FinalizeRunResult:
    """Resultado consolidado de finalizar una corrida."""

    status: Literal["PASS", "BLOCKED", "FAIL"]
    contract_id: str
    period: str
    run_id: str
    steps: tuple[FinalizationStep, ...]
    publication_path: str | None
    package_path: str | None
    package_sha256: str | None
    lifecycle_manifest_path: str | None
    blockers: tuple[str, ...]
    next_action: str

    @property
    def passed(self) -> bool:
        return self.status == "PASS"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class FinalizeRangeResult:
    """Resultado de finalizar un rango mensual en orden cronológico."""

    status: Literal["PASS", "FAIL"]
    contract_id: str
    start_period: str
    end_period: str
    batch_id: str | None
    results: tuple[FinalizeRunResult, ...]
    range_package_path: str | None
    range_package_sha256: str | None
    range_package_reused: bool

    @property
    def passed(self) -> bool:
        return self.status == "PASS"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class FinalizationService:
    """Ejecuta verify → validate → eligibility → publish → package → verify."""

    def __init__(
        self,
        project: ProjectConfiguration,
        *,
        runs_root: Path | None = None,
        package_root: Path | None = None,
    ) -> None:
        self.project = project
        self.runs_root = runs_root
        self.package_root = (
            package_root.expanduser().resolve()
            if package_root is not None
            else (project.repo_root / "packages").resolve()
        )
        self.lifecycle = LifecycleService(project, runs_root=runs_root)
        self.run_repository = RunRepository(project.repo_root, runs_root)
        self.batch_repository = BatchRepository(self.run_repository.runs_root)
        self.catalog = RunCatalogService(
            project,
            runs_root=self.run_repository.runs_root,
            package_root=self.package_root,
        )

    def finalize_run(self, period: str | Period, run_id: str) -> FinalizeRunResult:
        parsed = parse_period(period)
        steps: list[FinalizationStep] = []

        run_dir = self.run_repository.resolve_run(
            self.project.contract.contract_id,
            parsed.yyyymm,
            run_id,
        )
        verification = self.run_repository.verify_run(run_dir)
        if not verification.passed:
            return FinalizeRunResult(
                status="FAIL",
                contract_id=self.project.contract.contract_id,
                period=parsed.yyyymm,
                run_id=run_id,
                steps=(
                    FinalizationStep(
                        "verify_run",
                        "BLOCKED",
                        f"La corrida no supera verificación: {verification.errors}",
                    ),
                ),
                publication_path=None,
                package_path=None,
                package_sha256=None,
                lifecycle_manifest_path=None,
                blockers=("postseal_verification_failed",),
                next_action="repair_or_recalculate_run",
            )
        steps.append(FinalizationStep("verify_run", "PASS", "Manifest y hashes verificados."))

        economic = self.lifecycle.economic_validation(
            parsed.yyyymm,
            run_id,
            reuse_equivalent=True,
        )
        steps.append(
            FinalizationStep(
                "economic_validation",
                "REUSED" if economic.reused else "PASS",
                f"Estado económico: {economic.record.status.value}.",
            )
        )

        performance = self.lifecycle.assess_performance(
            parsed.yyyymm,
            run_id,
            reason="automatic_finalize",
            reuse_equivalent=True,
        )
        steps.append(
            FinalizationStep(
                "performance_assessment",
                "REUSED" if performance.reused else "PASS",
                f"Estado performance: {performance.record.status.value}.",
            )
        )

        eligibility = self.lifecycle.decide_publication_eligibility(
            parsed.yyyymm,
            run_id,
            economic=economic,
            performance=performance,
            reuse_equivalent=True,
        )
        steps.append(
            FinalizationStep(
                "publication_eligibility",
                (
                    "REUSED"
                    if eligibility.reused and eligibility.record.accepted
                    else ("PASS" if eligibility.record.accepted else "BLOCKED")
                ),
                (
                    "Corrida elegible para publicar."
                    if eligibility.record.accepted
                    else f"Bloqueos: {list(eligibility.record.reasons)}."
                ),
            )
        )

        if eligibility.record.status != PublicationEligibilityStatus.ELIGIBLE:
            projection = self.lifecycle.snapshot(parsed.yyyymm, run_id, reuse_equivalent=True)
            return FinalizeRunResult(
                status="BLOCKED",
                contract_id=self.project.contract.contract_id,
                period=parsed.yyyymm,
                run_id=run_id,
                steps=tuple(steps),
                publication_path=None,
                package_path=None,
                package_sha256=None,
                lifecycle_manifest_path=projection.path.as_posix(),
                blockers=eligibility.record.reasons,
                next_action="resolve_eligibility_blockers",
            )

        expected_publication_dir = (
            self.run_repository.publication_root
            / self.project.contract.contract_id
            / parsed.yyyymm
            / run_id
        )
        publication_existed = expected_publication_dir.is_dir()
        publication, publication_dir = publish_run(
            self.project,
            parsed,
            run_id,
            runs_root=self.runs_root,
            eligibility=eligibility.record,
        )
        publication_reused = publication_existed
        steps.append(
            FinalizationStep(
                "publish",
                "REUSED" if publication_reused else "PASS",
                f"Publicación: {publication.publication_id}.",
            )
        )

        package: OfficialPackageResult = build_official_package(
            self.project,
            parsed,
            run_id,
            runs_root=self.runs_root,
            output_dir=self.package_root,
            reuse_existing=True,
        )
        if not package.verification.passed:
            raise DataContractError("El package generado no supera verificación final.")
        steps.append(
            FinalizationStep(
                "package_and_verify",
                "REUSED" if package.reused else "PASS",
                f"ZIP verificado: {package.archive.name}.",
            )
        )

        manifest = self.run_repository.load_manifest(run_dir)
        package_record = self.lifecycle.package_record(
            manifest=manifest,
            eligibility=eligibility,
            publication=publication,
            package_manifest=package.package_manifest.model_dump(mode="json"),
            archive=package.archive,
            archive_sha256=package.archive_sha256,
            sidecar=package.sidecar,
            verification_status=package.verification.status,
            reuse_equivalent=True,
        )
        steps.append(
            FinalizationStep(
                "package_record",
                "REUSED" if package_record.reused else "PASS",
                f"Registro: {package_record.record.record_id}.",
            )
        )
        projection = self.lifecycle.snapshot(parsed.yyyymm, run_id, reuse_equivalent=True)
        steps.append(
            FinalizationStep(
                "lifecycle_manifest_v2",
                "REUSED" if projection.reused else "PASS",
                f"Estado v2: {projection.record.manifest_id}.",
            )
        )
        return FinalizeRunResult(
            status="PASS",
            contract_id=self.project.contract.contract_id,
            period=parsed.yyyymm,
            run_id=run_id,
            steps=tuple(steps),
            publication_path=publication_dir.as_posix(),
            package_path=package.archive.as_posix(),
            package_sha256=package.archive_sha256,
            lifecycle_manifest_path=projection.path.as_posix(),
            blockers=(),
            next_action="completed",
        )

    def finalize_range(
        self,
        start: str | Period,
        end: str | Period,
        *,
        continue_on_error: bool = False,
        batch_id: str | None = None,
    ) -> FinalizeRangeResult:
        first = parse_period(start)
        last = parse_period(end)
        if first > last:
            raise ValueError("El período inicial no puede ser posterior al final.")

        batch = None
        if batch_id is not None:
            batch = self.batch_repository.load(self.project.contract.contract_id, batch_id)
            if batch.start_period != first.yyyymm or batch.end_period != last.yyyymm:
                raise DataContractError("El batch no corresponde al rango solicitado.")

        results: list[FinalizeRunResult] = []
        current = first
        while current <= last:
            try:
                if batch is None:
                    run_id = self._selected_complete_run(current)
                else:
                    checkpoint = batch.record_for(current)
                    if (
                        checkpoint.status != BatchPeriodStatus.COMPLETED
                        or checkpoint.run_id is None
                    ):
                        raise DataContractError(
                            f"El batch no tiene una corrida completa para {current.yyyymm}."
                        )
                    run_id = checkpoint.run_id
                result = self.finalize_run(current, run_id)
            except (DataContractError, OSError, ValueError) as exc:
                result = FinalizeRunResult(
                    status="FAIL",
                    contract_id=self.project.contract.contract_id,
                    period=current.yyyymm,
                    run_id="<missing>",
                    steps=(FinalizationStep("finalize", "BLOCKED", str(exc)),),
                    publication_path=None,
                    package_path=None,
                    package_sha256=None,
                    lifecycle_manifest_path=None,
                    blockers=(type(exc).__name__,),
                    next_action="inspect_error",
                )
            results.append(result)
            if not result.passed and not continue_on_error:
                break
            current = current.shift(1)

        range_package_path: str | None = None
        range_package_sha256: str | None = None
        range_package_reused = False
        passed = len(results) == self._period_count(first, last) and all(
            item.passed for item in results
        )
        if passed:
            package = RangePackageService(
                self.project,
                runs_root=self.run_repository.runs_root,
                package_root=self.package_root,
            ).build(first, last, results, batch_id=batch_id)
            range_package_path = package.archive.as_posix()
            range_package_sha256 = package.archive_sha256
            range_package_reused = package.reused

        return FinalizeRangeResult(
            status="PASS" if passed else "FAIL",
            contract_id=self.project.contract.contract_id,
            start_period=first.yyyymm,
            end_period=last.yyyymm,
            batch_id=batch_id,
            results=tuple(results),
            range_package_path=range_package_path,
            range_package_sha256=range_package_sha256,
            range_package_reused=range_package_reused,
        )

    @staticmethod
    def _period_count(first: Period, last: Period) -> int:
        count = 0
        current = first
        while current <= last:
            count += 1
            current = current.shift(1)
        return count

    def _selected_complete_run(self, period: Period) -> str:
        try:
            candidate = self.catalog.resolve(period, "current")
            run_dir = self.run_repository.resolve_run(
                self.project.contract.contract_id, period.yyyymm, candidate
            )
            manifest = self.run_repository.load_manifest(run_dir)
            if manifest.sealed and manifest.complete and manifest.options.full_run:
                return candidate
        except (OSError, ValueError):
            pass
        return self._latest_complete_run(period)

    def _latest_complete_run(self, period: Period) -> str:
        for run_dir in self.run_repository.list_runs(
            self.project.contract.contract_id,
            period.yyyymm,
        ):
            try:
                manifest = self.run_repository.load_manifest(run_dir)
            except (OSError, ValueError):
                continue
            if manifest.sealed and manifest.complete and manifest.options.full_run:
                return manifest.run_id
        raise FileNotFoundError(f"No existe una corrida completa y sellada para {period.yyyymm}.")


__all__ = [
    "FinalizationService",
    "FinalizationStep",
    "FinalizeRangeResult",
    "FinalizeRunResult",
]
