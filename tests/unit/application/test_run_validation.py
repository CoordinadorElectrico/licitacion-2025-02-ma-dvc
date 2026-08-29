"""Validación independiente de corridas selladas."""

from __future__ import annotations

import json
from pathlib import Path

from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.application.run_validation import validate_sealed_run
from licitacion_2025_02.application.run_workspace import combined_file_set_hash
from licitacion_2025_02.domain.lifecycle import (
    LifecycleRecordReference,
    PublicationEligibilityDecision,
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
from licitacion_2025_02.infrastructure.lifecycle_repository import LifecycleRepository
from licitacion_2025_02.infrastructure.run_repository import RunRepository

ROOT = Path(__file__).resolve().parents[3]
_DIGEST = "a" * 64


def _sealed_run(tmp_path: Path, *, legacy: bool = True) -> tuple[str, Path]:
    project = load_project_configuration(ROOT)
    repository = RunRepository(project.repo_root, tmp_path / "runs")
    run_id = "202606-20260808T120000Z-abcdef123456"
    paths = repository.create(project.contract.contract_id, "202606", run_id)
    output = paths.outputs / "result.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text('{"ok":true}\n', encoding="utf-8", newline="\n")
    check = ValidationCheck(
        check_id="run.test",
        category=ValidationCategory.RUN_INTEGRITY,
        status=ValidationStatus.PASS,
        title="Test",
        message="PASS",
    )
    report = ValidationReport(
        report_id=f"validation-202606-{run_id}",
        contract_id=project.contract.contract_id,
        tender_id=project.tender.tender_id,
        period="202606",
        run_id=run_id,
        generated_at_utc="2026-08-08T12:00:00+00:00",
        status=ValidationStatus.PASS,
        policy_id=project.validation.policy_id,
        policy_sha256=sha256_file(project.validation_path),
        artifact_set_sha256=_DIGEST,
        duration_seconds=1.0,
        rows_scanned=1,
        rows_per_second=1.0,
        checks=(check,),
        summary=summarize_checks([check]),
        decision=ValidationDecision(
            preseal_eligible=True,
            formal_status_accepted=True,
            performance_gate_passed=True,
            clean_run=True,
            postseal_verification_status="PENDING",
            publishable=False,
        ),
        performance_gate={"status": "PASS"},
    )
    validation = paths.validation / "validation_report.json"
    validation.parent.mkdir(parents=True, exist_ok=True)
    validation.write_text(
        json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    records = []
    for path, role in ((output, FileRole.OUTPUT), (validation, FileRole.VALIDATION)):
        relative = path.relative_to(paths.run_dir).as_posix()
        records.append(
            RunFileRecord(
                role=role,
                logical_path=relative,
                stored_path=relative,
                size_bytes=path.stat().st_size,
                sha256=sha256_file(path),
            )
        )
    manifest = RunManifest(
        run_id=run_id,
        contract_id=project.contract.contract_id,
        period="202606",
        status=RunStatus.VALIDATED if legacy else RunStatus.COMPLETED,
        sealed=True,
        complete=True,
        publishable=legacy,
        application_version="0.4.0-dev",
        git=GitMetadata(
            available=True,
            commit="b" * 40,
            short_commit="b" * 12,
            branch="feat/test",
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
            from_stage="ma",
            to_stage="reportes",
            full_run=True,
            dry_run=False,
            force=False,
            resume=False,
            allow_dirty=False,
            snapshot_mode=SnapshotMode.CONTENT_STORE,
        ),
        lifecycle=RunLifecycle(
            started_at_utc="2026-08-08T11:00:00+00:00",
            finished_at_utc="2026-08-08T12:00:00+00:00",
            duration_seconds=3600,
        ),
        configuration_set_sha256=_DIGEST,
        effective_configuration_set_sha256=_DIGEST,
        source_set_sha256=_DIGEST,
        template_sha256=_DIGEST,
        input_set_sha256=_DIGEST,
        output_set_sha256=combined_file_set_hash(tuple(records)),
        schema_versions={"validation_report": "1.0.0"},
        files=tuple(records),
        metrics={"performance_gate": {"status": "PASS"}},
    )
    repository.seal(paths, manifest)
    return run_id, paths.run_dir


def test_sealed_run_requires_formal_and_crypto_pass(tmp_path: Path) -> None:
    run_id, _ = _sealed_run(tmp_path)
    project = load_project_configuration(ROOT)
    result = validate_sealed_run(
        project,
        "2026-06",
        run_id,
        runs_root=tmp_path / "runs",
    )
    assert result.passed
    assert result.publishable
    assert result.decision.postseal_verification_status == "PASS"


def test_tampering_blocks_publication(tmp_path: Path) -> None:
    run_id, run_dir = _sealed_run(tmp_path)
    validation = run_dir / "validation" / "validation_report.json"
    validation.write_text("{}\n", encoding="utf-8", newline="\n")
    project = load_project_configuration(ROOT)
    result = validate_sealed_run(
        project,
        "202606",
        run_id,
        runs_root=tmp_path / "runs",
    )
    assert not result.passed
    assert "postseal_verification_failed" in result.errors


def test_completed_run_can_use_accepted_lifecycle_eligibility(tmp_path: Path) -> None:
    run_id, run_dir = _sealed_run(tmp_path, legacy=False)
    project = load_project_configuration(ROOT)
    eligibility = PublicationEligibilityDecision(
        decision_id="eligibility-1",
        contract_id=project.contract.contract_id,
        period="202606",
        run_id=run_id,
        generated_at_utc="2026-08-28T12:00:00+00:00",
        operator="alvaro",
        run_manifest_sha256=sha256_file(run_dir / "run_manifest.json"),
        economic_validation=LifecycleRecordReference(record_id="economic-1", sha256=_DIGEST),
        performance_assessment=LifecycleRecordReference(record_id="performance-1", sha256=_DIGEST),
        policy_id=project.validation.policy_id,
        policy_sha256=sha256_file(project.validation_path),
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
    LifecycleRepository(tmp_path / "runs").append(
        contract_id=project.contract.contract_id,
        period="202606",
        run_id=run_id,
        kind="publication_eligibility",
        record_id=eligibility.decision_id,
        record=eligibility,
    )

    result = validate_sealed_run(project, "202606", run_id, runs_root=tmp_path / "runs")

    assert result.passed
    assert result.publishable
    assert "manifest_not_publishable" not in result.errors
