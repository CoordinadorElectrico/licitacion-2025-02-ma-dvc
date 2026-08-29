"""Pruebas del lifecycle desacoplado de cálculo, economía y performance."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

import licitacion_2025_02.application.lifecycle_service as lifecycle_service_module
from licitacion_2025_02.application.lifecycle_service import LifecycleService
from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.application.run_workspace import combined_file_set_hash
from licitacion_2025_02.domain.lifecycle import (
    EconomicValidationStatus,
    PerformanceAssessmentStatus,
    PublicationEligibilityStatus,
)
from licitacion_2025_02.domain.runs import (
    FileRole,
    GitMetadata,
    RunFileRecord,
    RunLifecycle,
    RunManifest,
    RunOptions,
    RunStatus,
    RuntimeMetadata,
    SnapshotMode,
)
from licitacion_2025_02.domain.validation import (
    ValidationCategory,
    ValidationCheck,
    ValidationDecision,
    ValidationReport,
    ValidationStatus,
    summarize_checks,
)
from licitacion_2025_02.infrastructure.hashing import sha256_file
from licitacion_2025_02.infrastructure.run_repository import RunRepository

ROOT = Path(__file__).resolve().parents[3]
_DIGEST = "a" * 64


def _record(run_dir: Path, path: Path, role: FileRole) -> RunFileRecord:
    relative = path.relative_to(run_dir).as_posix()
    return RunFileRecord(
        role=role,
        logical_path=relative,
        stored_path=relative,
        size_bytes=path.stat().st_size,
        sha256=sha256_file(path),
    )


def _create_run(tmp_path: Path, *, performance_passes: bool) -> tuple[LifecycleService, str]:
    project = load_project_configuration(ROOT)
    runs_root = tmp_path / "runs"
    repository = RunRepository(ROOT, runs_root)
    run_id = "202606-20260828T120000Z-abcdef123456"
    paths = repository.create(project.contract.contract_id, "202606", run_id)

    output = paths.outputs / "result.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text('{"dvc_usd":"1"}\n', encoding="utf-8", newline="\n")

    budget = paths.inputs / "effective" / "config" / "performance" / "budgets.toml"
    budget.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "config" / "performance" / "budgets.toml", budget)

    economic = ValidationCheck(
        check_id="economic.pass",
        category=ValidationCategory.DVC,
        status=ValidationStatus.PASS,
        title="Economía",
        message="PASS",
    )
    performance = ValidationCheck(
        check_id="performance.initial",
        category=ValidationCategory.PERFORMANCE,
        status=(ValidationStatus.PASS if performance_passes else ValidationStatus.FAIL),
        title="Performance inicial",
        message="Resultado inicial",
    )
    checks = (economic, performance)
    report = ValidationReport(
        report_id=f"validation-{run_id}",
        contract_id=project.contract.contract_id,
        tender_id=project.tender.tender_id,
        period="202606",
        run_id=run_id,
        generated_at_utc="2026-08-28T12:01:00+00:00",
        status=(ValidationStatus.PASS if performance_passes else ValidationStatus.FAIL),
        policy_id=project.validation.policy_id,
        policy_sha256=sha256_file(project.validation_path),
        artifact_set_sha256=_DIGEST,
        duration_seconds=1.0,
        rows_scanned=1,
        rows_per_second=1.0,
        checks=checks,
        summary=summarize_checks(checks),
        decision=ValidationDecision(
            preseal_eligible=performance_passes,
            formal_status_accepted=performance_passes,
            performance_gate_passed=performance_passes,
            clean_run=True,
            postseal_verification_status="PENDING",
            publishable=False,
        ),
        performance_gate={"status": "PASS" if performance_passes else "FAIL"},
    )
    validation_path = paths.validation / "validation_report.json"
    validation_path.parent.mkdir(parents=True, exist_ok=True)
    validation_path.write_text(
        report.model_dump_json(indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    metrics = {
        "workflow_duration_seconds": 240.0 if performance_passes else 1_500.0,
        "stage_durations_seconds": {"dvc": 90.0},
        "performance": {
            "assigned_withdrawals": {"rows_per_second": 120_000.0},
            "purchase_point_energy": {
                "z2_rows_per_second": 55_000.0,
                "z3_rows_per_second": 54_000.0,
            },
        },
    }
    files = (
        _record(paths.run_dir, output, FileRole.OUTPUT),
        _record(paths.run_dir, validation_path, FileRole.VALIDATION),
        _record(paths.run_dir, budget, FileRole.CONFIGURATION),
    )
    manifest = RunManifest(
        run_id=run_id,
        contract_id=project.contract.contract_id,
        period="202606",
        status=RunStatus.COMPLETED,
        sealed=True,
        complete=True,
        publishable=False,
        application_version="0.4.10",
        git=GitMetadata(
            available=True,
            commit="b" * 40,
            short_commit="b" * 12,
            branch="feat/lifecycle",
            dirty=False,
            status_sha256=_DIGEST,
            diff_sha256=_DIGEST,
        ),
        runtime=RuntimeMetadata(
            operator="alvaro",
            hostname="host",
            platform="Windows",
            python_version="3.12.3",
            python_implementation="CPython",
            python_executable="python.exe",
            dependency_fingerprint=_DIGEST,
            dependency_count=1,
        ),
        options=RunOptions(
            from_stage="preflight",
            to_stage="reportes",
            full_run=True,
            dry_run=False,
            force=False,
            resume=False,
            allow_dirty=False,
            snapshot_mode=SnapshotMode.CONTENT_STORE,
        ),
        lifecycle=RunLifecycle(
            started_at_utc="2026-08-28T12:00:00+00:00",
            finished_at_utc="2026-08-28T12:01:00+00:00",
            duration_seconds=60.0,
        ),
        configuration_set_sha256=_DIGEST,
        effective_configuration_set_sha256=_DIGEST,
        source_set_sha256=_DIGEST,
        template_sha256=_DIGEST,
        input_set_sha256=_DIGEST,
        output_set_sha256=combined_file_set_hash(files),
        schema_versions={"run_manifest": "1.0.0"},
        files=files,
        metrics=metrics,
    )
    repository.seal(paths, manifest)
    return LifecycleService(project, runs_root=runs_root), run_id


def test_economic_validation_ignores_performance_failure(tmp_path: Path) -> None:
    service, run_id = _create_run(tmp_path, performance_passes=False)

    economic = service.economic_validation("202606", run_id)
    performance = service.assess_performance("202606", run_id)
    eligibility = service.decide_publication_eligibility(
        "202606", run_id, economic=economic, performance=performance
    )

    assert economic.record.status is EconomicValidationStatus.PASS
    assert performance.record.status is PerformanceAssessmentStatus.FAIL
    assert eligibility.record.status is PublicationEligibilityStatus.BLOCKED
    assert eligibility.record.reasons == ("performance_assessment_not_passed",)


def test_performance_reevaluation_is_append_only_and_does_not_touch_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fixed = datetime(2026, 8, 29, 2, 50, 31, 553083, tzinfo=UTC)

    class FrozenDateTime:
        @staticmethod
        def now(timezone: object) -> datetime:
            return fixed

    monkeypatch.setattr(lifecycle_service_module, "datetime", FrozenDateTime)
    monkeypatch.setattr(lifecycle_service_module, "_LAST_RECORD_INSTANT", None)

    service, run_id = _create_run(tmp_path, performance_passes=True)
    run_dir = service.run_repository.resolve_run(
        service.project.contract.contract_id, "202606", run_id
    )
    before = sha256_file(run_dir / "run_manifest.json")

    first = service.assess_performance("202606", run_id, reason="first")
    second = service.assess_performance("202606", run_id, reason="second")

    assert first.record.status is PerformanceAssessmentStatus.PASS
    assert second.record.supersedes_assessment_id == first.record.assessment_id
    assert first.record.assessment_id < second.record.assessment_id
    assert first.path != second.path
    assert sha256_file(run_dir / "run_manifest.json") == before


def test_passing_records_produce_eligible_v2_projection(tmp_path: Path) -> None:
    service, run_id = _create_run(tmp_path, performance_passes=True)

    economic = service.economic_validation("202606", run_id)
    performance = service.assess_performance("202606", run_id)
    eligibility = service.decide_publication_eligibility(
        "202606", run_id, economic=economic, performance=performance
    )
    projection = service.snapshot("202606", run_id)

    assert eligibility.record.accepted
    assert eligibility.record.status is PublicationEligibilityStatus.ELIGIBLE
    assert projection.record.next_action == "publish"
    assert projection.record.calculation_status is RunStatus.COMPLETED


def test_lifecycle_storage_uses_compact_directories_for_windows_paths(
    tmp_path: Path,
) -> None:
    service, run_id = _create_run(tmp_path, performance_passes=True)

    economic = service.economic_validation("202606", run_id)
    performance = service.assess_performance("202606", run_id)
    eligibility = service.decide_publication_eligibility(
        "202606",
        run_id,
        economic=economic,
        performance=performance,
    )
    projection = service.snapshot("202606", run_id)

    assert economic.path.parent.name == "economic"
    assert performance.path.parent.name == "performance"
    assert eligibility.path.parent.name == "eligibility"
    assert projection.path.parent.name == "manifests"

    lifecycle_root = service.repository.run_root(
        service.project.contract.contract_id,
        "202606",
        run_id,
    )
    assert not (lifecycle_root / "economic_validations").exists()
    assert not (lifecycle_root / "performance_assessments").exists()
    assert not (lifecycle_root / "publication_eligibility").exists()
    assert not (lifecycle_root / "run_manifests_v2").exists()
