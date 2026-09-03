"""Pruebas de la finalización guiada e idempotente."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from licitacion_2025_02.application import finalization as module
from licitacion_2025_02.application.finalization import (
    FinalizationService,
    FinalizeRunResult,
)
from licitacion_2025_02.application.lifecycle_service import StoredLifecycleRecord
from licitacion_2025_02.application.project_configuration import ProjectConfiguration
from licitacion_2025_02.domain.batches import (
    BatchManifest,
    BatchPeriodRecord,
    BatchPeriodStatus,
    BatchStatus,
)
from licitacion_2025_02.domain.lifecycle import (
    EconomicValidationRecord,
    EconomicValidationStatus,
    LifecycleRecordReference,
    PackageRecord,
    PackageRecordStatus,
    PerformanceAssessmentCheck,
    PerformanceAssessmentRecord,
    PerformanceAssessmentStatus,
    PublicationEligibilityDecision,
    PublicationEligibilityStatus,
    RunManifestV2,
)
from licitacion_2025_02.domain.runs import (
    PublicationRecord,
    RunStatus,
    SnapshotMode,
    VerificationReport,
)

_DIGEST = "a" * 64


def _stored(record: Any, tmp_path: Path, name: str, *, reused: bool = False) -> Any:
    path = tmp_path / f"{name}.json"
    path.write_text("{}\n", encoding="utf-8")
    return StoredLifecycleRecord(record, path, _DIGEST, reused=reused)


def _economic() -> EconomicValidationRecord:
    return EconomicValidationRecord(
        record_id="economic-1",
        contract_id="licitacion_2025_02",
        period="202606",
        run_id="run-1",
        generated_at_utc="2026-08-28T12:00:00+00:00",
        operator="alvaro",
        run_manifest_sha256=_DIGEST,
        output_set_sha256=_DIGEST,
        verification_status="PASS",
        formal_report_id="validation-1",
        formal_report_sha256=_DIGEST,
        formal_status="PASS",
        status=EconomicValidationStatus.PASS,
        input_fingerprint_sha256=_DIGEST,
    )


def _performance() -> PerformanceAssessmentRecord:
    return PerformanceAssessmentRecord(
        assessment_id="performance-1",
        contract_id="licitacion_2025_02",
        period="202606",
        run_id="run-1",
        generated_at_utc="2026-08-28T12:00:01+00:00",
        operator="alvaro",
        reason="automatic_finalize",
        run_manifest_sha256=_DIGEST,
        metrics_sha256=_DIGEST,
        budget_id="budget",
        budget_sha256=_DIGEST,
        status=PerformanceAssessmentStatus.PASS,
        enforcement="publish",
        checks=(
            PerformanceAssessmentCheck(
                rule_id="workflow",
                status="PASS",
                metric_path="workflow_duration_seconds",
                observed=1.0,
                threshold=2.0,
                operator="le",
                unit="seconds",
            ),
        ),
        input_fingerprint_sha256=_DIGEST,
    )


def _eligibility() -> PublicationEligibilityDecision:
    return PublicationEligibilityDecision(
        decision_id="eligibility-1",
        contract_id="licitacion_2025_02",
        period="202606",
        run_id="run-1",
        generated_at_utc="2026-08-28T12:00:02+00:00",
        operator="alvaro",
        run_manifest_sha256=_DIGEST,
        economic_validation=LifecycleRecordReference(record_id="economic-1", sha256=_DIGEST),
        performance_assessment=LifecycleRecordReference(record_id="performance-1", sha256=_DIGEST),
        policy_id="policy",
        policy_sha256=_DIGEST,
        run_verification_status="PASS",
        calculation_complete=True,
        calculation_sealed=True,
        git_clean=True,
        snapshot_immutable=True,
        performance_required=True,
        status=PublicationEligibilityStatus.ELIGIBLE,
        accepted=True,
        input_fingerprint_sha256=_DIGEST,
    )


class _FakeLifecycle:
    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.calls: list[str] = []

    def economic_validation(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append("economic")
        return _stored(_economic(), self.tmp_path, "economic", reused=True)

    def assess_performance(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append("performance")
        return _stored(_performance(), self.tmp_path, "performance", reused=True)

    def decide_publication_eligibility(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append("eligibility")
        return _stored(_eligibility(), self.tmp_path, "eligibility", reused=True)

    def package_record(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append("package_record")
        record = PackageRecord(
            record_id="package-record-1",
            contract_id="licitacion_2025_02",
            period="202606",
            run_id="run-1",
            generated_at_utc="2026-08-28T12:00:03+00:00",
            operator="alvaro",
            publication_id="publication-1",
            publication_eligibility=LifecycleRecordReference(
                record_id="eligibility-1", sha256=_DIGEST
            ),
            package_id="package-1",
            archive_name="package.zip",
            archive_sha256=_DIGEST,
            archive_size_bytes=1,
            sidecar_name="package.zip.sha256",
            package_manifest_sha256=_DIGEST,
            package_content_set_sha256=_DIGEST,
            verification_status="PASS",
            status=PackageRecordStatus.VERIFIED,
            input_fingerprint_sha256=_DIGEST,
        )
        return _stored(record, self.tmp_path, "package-record", reused=True)

    def snapshot(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append("snapshot")
        record = RunManifestV2(
            manifest_id="lifecycle-1",
            generated_at_utc="2026-08-28T12:00:04+00:00",
            contract_id="licitacion_2025_02",
            period="202606",
            run_id="run-1",
            source_run_manifest_sha256=_DIGEST,
            source_output_set_sha256=_DIGEST,
            calculation_status=RunStatus.COMPLETED,
            calculation_complete=True,
            calculation_sealed=True,
            economic_validation=LifecycleRecordReference(record_id="economic-1", sha256=_DIGEST),
            economic_status=EconomicValidationStatus.PASS,
            performance_assessment=LifecycleRecordReference(
                record_id="performance-1", sha256=_DIGEST
            ),
            performance_status=PerformanceAssessmentStatus.PASS,
            publication_eligibility=LifecycleRecordReference(
                record_id="eligibility-1", sha256=_DIGEST
            ),
            publication_eligibility_status=PublicationEligibilityStatus.ELIGIBLE,
            publication_id="publication-1",
            publication_status="PUBLISHED",
            package_record=LifecycleRecordReference(record_id="package-record-1", sha256=_DIGEST),
            package_status=PackageRecordStatus.VERIFIED,
            next_action="completed",
            input_fingerprint_sha256=_DIGEST,
        )
        return _stored(record, self.tmp_path, "projection", reused=True)


def test_finalize_run_executes_ordered_idempotent_lifecycle(
    tmp_path: Path, monkeypatch: Any
) -> None:
    project = cast(
        ProjectConfiguration,
        SimpleNamespace(
            repo_root=tmp_path,
            contract=SimpleNamespace(contract_id="licitacion_2025_02"),
        ),
    )
    service = FinalizationService(project, runs_root=tmp_path / "runs")
    fake = _FakeLifecycle(tmp_path)
    service.lifecycle = cast(Any, fake)

    run_dir = tmp_path / "runs" / "licitacion_2025_02" / "202606" / "run-1"
    run_dir.mkdir(parents=True)
    publication_dir = tmp_path / "runs" / "_published" / "licitacion_2025_02" / "202606" / "run-1"
    publication_dir.mkdir(parents=True)
    manifest = SimpleNamespace(run_id="run-1")
    monkeypatch.setattr(service.run_repository, "resolve_run", lambda *args: run_dir)
    monkeypatch.setattr(
        service.run_repository,
        "verify_run",
        lambda *args: VerificationReport(target="run-1", status="PASS", checked_files=1),
    )
    monkeypatch.setattr(service.run_repository, "load_manifest", lambda *args: manifest)

    publication = PublicationRecord(
        publication_id="publication-1",
        contract_id="licitacion_2025_02",
        period="202606",
        run_id="run-1",
        published_at_utc="2026-08-28T12:00:03+00:00",
        operator="alvaro",
        run_manifest_sha256=_DIGEST,
        output_set_sha256=_DIGEST,
        files=(),
    )
    monkeypatch.setattr(
        module, "publish_run", lambda *args, **kwargs: (publication, publication_dir)
    )

    archive = tmp_path / "package.zip"
    archive.write_bytes(b"x")
    sidecar = tmp_path / "package.zip.sha256"
    sidecar.write_text(_DIGEST + "  package.zip\n", encoding="utf-8")
    package_manifest = SimpleNamespace(
        model_dump=lambda mode: {
            "package_id": "package-1",
            "package_content_set_sha256": _DIGEST,
        }
    )
    monkeypatch.setattr(
        module,
        "build_official_package",
        lambda *args, **kwargs: SimpleNamespace(
            archive=archive,
            archive_sha256=_DIGEST,
            sidecar=sidecar,
            package_manifest=package_manifest,
            verification=VerificationReport(target="package.zip", status="PASS", checked_files=1),
            reused=True,
        ),
    )

    result = service.finalize_run("202606", "run-1")

    assert result.passed
    assert fake.calls == ["economic", "performance", "eligibility", "package_record", "snapshot"]
    assert [step.step for step in result.steps] == [
        "verify_run",
        "economic_validation",
        "performance_assessment",
        "publication_eligibility",
        "publish",
        "package_and_verify",
        "package_record",
        "lifecycle_manifest_v2",
    ]
    assert next(step for step in result.steps if step.step == "publish").status == "REUSED"
    assert (
        next(step for step in result.steps if step.step == "package_and_verify").status == "REUSED"
    )


def test_finalize_range_uses_exact_batch_runs_and_builds_consolidated_package(
    tmp_path: Path, monkeypatch: Any
) -> None:
    project = cast(
        ProjectConfiguration,
        SimpleNamespace(
            repo_root=tmp_path,
            contract=SimpleNamespace(contract_id="licitacion_2025_02"),
        ),
    )
    service = FinalizationService(
        project,
        runs_root=tmp_path / "runs",
        package_root=tmp_path / "packages",
    )
    created = "2026-08-29T12:00:00+00:00"
    batch = BatchManifest(
        batch_id="batch-202601-202602",
        contract_id="licitacion_2025_02",
        start_period="202601",
        end_period="202602",
        created_at_utc=created,
        updated_at_utc=created,
        status=BatchStatus.COMPLETED,
        revision=4,
        sealed=True,
        snapshot_mode=SnapshotMode.CONTENT_STORE,
        application_version="0.4.10",
        git_commit="b" * 40,
        periods=(
            BatchPeriodRecord(
                period="202601",
                status=BatchPeriodStatus.COMPLETED,
                attempts=1,
                run_id="run-jan",
                started_at_utc=created,
                finished_at_utc=created,
                next_action="finalize",
            ),
            BatchPeriodRecord(
                period="202602",
                status=BatchPeriodStatus.COMPLETED,
                attempts=1,
                run_id="run-feb",
                started_at_utc=created,
                finished_at_utc=created,
                next_action="finalize",
            ),
        ),
    )
    service.batch_repository.create(batch)
    observed: list[tuple[str, str]] = []

    def fake_finalize(period: Any, run_id: str) -> FinalizeRunResult:
        selected = str(getattr(period, "yyyymm", period))
        observed.append((selected, run_id))
        package = tmp_path / "monthly" / selected / f"{run_id}.zip"
        package.parent.mkdir(parents=True, exist_ok=True)
        package.write_bytes(b"monthly")
        return FinalizeRunResult(
            status="PASS",
            contract_id="licitacion_2025_02",
            period=selected,
            run_id=run_id,
            steps=(),
            publication_path=(tmp_path / "published" / selected / run_id).as_posix(),
            package_path=package.as_posix(),
            package_sha256=_DIGEST,
            lifecycle_manifest_path=None,
            blockers=(),
            next_action="completed",
        )

    class FakeRangePackageService:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            del args, kwargs

        def build(self, start: Any, end: Any, results: Any, *, batch_id: str | None) -> Any:
            assert str(getattr(start, "yyyymm", start)) == "202601"
            assert str(getattr(end, "yyyymm", end)) == "202602"
            assert [item.run_id for item in results] == ["run-jan", "run-feb"]
            assert batch_id == "batch-202601-202602"
            archive = tmp_path / "packages" / "range.zip"
            archive.parent.mkdir(parents=True, exist_ok=True)
            archive.write_bytes(b"range")
            return SimpleNamespace(
                archive=archive,
                archive_sha256=_DIGEST,
                reused=False,
            )

    monkeypatch.setattr(service, "finalize_run", fake_finalize)
    monkeypatch.setattr(module, "RangePackageService", FakeRangePackageService)

    result = service.finalize_range(
        "202601",
        "202602",
        batch_id="batch-202601-202602",
    )

    assert result.passed
    assert observed == [("202601", "run-jan"), ("202602", "run-feb")]
    assert result.range_package_path == (tmp_path / "packages" / "range.zip").as_posix()
    assert result.range_package_sha256 == _DIGEST
    assert not result.range_package_reused
