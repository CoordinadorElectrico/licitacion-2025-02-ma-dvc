"""Pruebas de la publicación explícita de corridas verificadas."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import cast

import pytest

from licitacion_2025_02.application import publication as publication_module
from licitacion_2025_02.application.project_configuration import ProjectConfiguration
from licitacion_2025_02.application.publication import publish_run, verify_target
from licitacion_2025_02.application.run_workspace import combined_file_set_hash
from licitacion_2025_02.domain.errors import DataContractError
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
from licitacion_2025_02.infrastructure.hashing import sha256_file
from licitacion_2025_02.infrastructure.lifecycle_repository import LifecycleRepository
from licitacion_2025_02.infrastructure.run_repository import RunRepository

_DIGEST = "a" * 64


def _project(root: Path) -> ProjectConfiguration:
    return cast(
        ProjectConfiguration,
        SimpleNamespace(
            repo_root=root,
            contract=SimpleNamespace(contract_id="licitacion_2025_02"),
        ),
    )


def _create_run(root: Path, *, publishable: bool) -> tuple[RunRepository, str, Path]:
    repository = RunRepository(root, root / "runs")
    run_id = "202606-20260807T120000Z-abcdef123456"
    paths = repository.create("licitacion_2025_02", "202606", run_id)
    output = paths.outputs / "reports" / "result.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text('{"status":"PASS"}\n', encoding="utf-8", newline="\n")
    relative = output.relative_to(paths.run_dir).as_posix()
    record = RunFileRecord(
        role=FileRole.OUTPUT,
        logical_path=relative,
        stored_path=relative,
        size_bytes=output.stat().st_size,
        sha256=sha256_file(output),
    )
    manifest = RunManifest(
        run_id=run_id,
        contract_id="licitacion_2025_02",
        period="202606",
        status=RunStatus.VALIDATED if publishable else RunStatus.COMPLETED,
        sealed=True,
        complete=True,
        publishable=publishable,
        application_version="0.4.0-dev",
        git=GitMetadata(
            available=True,
            commit="b" * 40,
            short_commit="b" * 12,
            branch="feat/040-runs-inmutables",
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
            dependency_count=10,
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
            started_at_utc="2026-08-07T12:00:00+00:00",
            finished_at_utc="2026-08-07T12:04:00+00:00",
            duration_seconds=240.0,
        ),
        configuration_set_sha256=_DIGEST,
        effective_configuration_set_sha256=_DIGEST,
        source_set_sha256=_DIGEST,
        template_sha256=_DIGEST,
        input_set_sha256=_DIGEST,
        output_set_sha256=combined_file_set_hash((record,)),
        schema_versions={"run_manifest": "1.0.0"},
        files=(record,),
    )
    repository.seal(paths, manifest)
    return repository, run_id, paths.run_dir


def test_publish_run_creates_immutable_publication_and_current_pointer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repository, run_id, run_dir = _create_run(tmp_path, publishable=True)
    monkeypatch.setattr(
        publication_module,
        "validate_sealed_run",
        lambda *args, **kwargs: SimpleNamespace(passed=True),
    )

    record, destination = publish_run(
        _project(tmp_path),
        "2026-06",
        run_id,
        runs_root=repository.runs_root,
    )

    assert record.status == "PUBLISHED"
    assert destination.is_dir()
    assert destination != run_dir
    assert (destination / "publication_manifest.json").is_file()
    assert repository.verify_run(destination).passed
    assert verify_target(destination, repo_root=tmp_path).passed


def test_publish_run_rejects_completed_but_nonpublishable_run(tmp_path: Path) -> None:
    repository, run_id, _ = _create_run(tmp_path, publishable=False)

    with pytest.raises(DataContractError, match="decisión vigente de elegibilidad"):
        publish_run(
            _project(tmp_path),
            "202606",
            run_id,
            runs_root=repository.runs_root,
        )


def _eligibility(run_id: str, manifest_sha256: str) -> PublicationEligibilityDecision:
    return PublicationEligibilityDecision(
        decision_id="eligibility-test-1",
        contract_id="licitacion_2025_02",
        period="202606",
        run_id=run_id,
        generated_at_utc="2026-08-28T12:00:00+00:00",
        operator="alvaro",
        run_manifest_sha256=manifest_sha256,
        economic_validation=LifecycleRecordReference(
            record_id="economic-test-1",
            sha256=_DIGEST,
        ),
        performance_assessment=LifecycleRecordReference(
            record_id="performance-test-1",
            sha256=_DIGEST,
        ),
        policy_id="test",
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


def test_publish_run_accepts_completed_run_with_lifecycle_eligibility(tmp_path: Path) -> None:
    repository, run_id, run_dir = _create_run(tmp_path, publishable=False)
    eligibility = _eligibility(run_id, sha256_file(run_dir / "run_manifest.json"))

    record, destination = publish_run(
        _project(tmp_path),
        "202606",
        run_id,
        runs_root=repository.runs_root,
        eligibility=eligibility,
    )

    assert record.status == "PUBLISHED"
    assert (destination / "publication_eligibility.json").is_file()
    assert repository.verify_run(destination).passed


def test_publish_run_loads_latest_accepted_eligibility(tmp_path: Path) -> None:
    repository, run_id, run_dir = _create_run(tmp_path, publishable=False)
    eligibility = _eligibility(run_id, sha256_file(run_dir / "run_manifest.json"))
    LifecycleRepository(repository.runs_root).append(
        contract_id="licitacion_2025_02",
        period="202606",
        run_id=run_id,
        kind="publication_eligibility",
        record_id=eligibility.decision_id,
        record=eligibility,
    )

    record, destination = publish_run(
        _project(tmp_path),
        "202606",
        run_id,
        runs_root=repository.runs_root,
    )

    assert record.run_id == run_id
    assert (destination / "publication_eligibility.json").is_file()
