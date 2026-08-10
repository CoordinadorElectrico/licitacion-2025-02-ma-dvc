"""Pruebas de contratos para corridas inmutables."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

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

_DIGEST = "a" * 64


def _file_record() -> RunFileRecord:
    return RunFileRecord(
        role=FileRole.OUTPUT,
        logical_path="outputs/reports/result.json",
        stored_path="outputs/reports/result.json",
        size_bytes=10,
        sha256=_DIGEST,
    )


def _manifest(*, dirty: bool = False, publishable: bool = True) -> RunManifest:
    return RunManifest(
        run_id="20260807T120000Z-abcdef123456",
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
            dirty=dirty,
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
            allow_dirty=dirty,
            snapshot_mode=SnapshotMode.CONTENT_STORE,
        ),
        lifecycle=RunLifecycle(
            started_at_utc="2026-08-07T12:00:00+00:00",
            finished_at_utc="2026-08-07T12:04:00+00:00",
            duration_seconds=240.0,
            snapshot_seconds=20.0,
            workflow_seconds=210.0,
            sealing_seconds=10.0,
        ),
        configuration_set_sha256=_DIGEST,
        effective_configuration_set_sha256=_DIGEST,
        source_set_sha256=_DIGEST,
        template_sha256=_DIGEST,
        input_set_sha256=_DIGEST,
        output_set_sha256=_DIGEST,
        schema_versions={"run_manifest": "1.0.0"},
        files=(_file_record(),),
    )


def test_validated_clean_run_can_be_publishable() -> None:
    manifest = _manifest()

    assert manifest.publishable is True
    assert manifest.status is RunStatus.VALIDATED
    assert manifest.files[0].role is FileRole.OUTPUT


def test_dirty_run_cannot_be_marked_publishable() -> None:
    with pytest.raises(ValidationError, match="publicable"):
        _manifest(dirty=True)


def test_partial_run_cannot_be_validated() -> None:
    payload = _manifest().model_dump(mode="python")
    payload["complete"] = False

    with pytest.raises(ValidationError, match="completa"):
        RunManifest.model_validate(payload)
