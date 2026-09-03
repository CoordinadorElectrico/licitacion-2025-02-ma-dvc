"""Pruebas del repositorio de corridas inmutables."""

from __future__ import annotations

import tempfile
import zipfile
from pathlib import Path

import pytest

from licitacion_2025_02.application.run_workspace import combined_file_set_hash
from licitacion_2025_02.domain.runs import (
    FileRole,
    GitMetadata,
    PublicationRecord,
    RunFileRecord,
    RunLifecycle,
    RunManifest,
    RunOptions,
    RunStatus,
    RuntimeMetadata,
    SnapshotMode,
)
from licitacion_2025_02.infrastructure.hashing import sha256_file
from licitacion_2025_02.infrastructure.run_repository import RunRepository

_DIGEST = "a" * 64


def _manifest(record: RunFileRecord) -> RunManifest:
    return RunManifest(
        run_id="202606-20260807T120000Z-abcdef123456",
        contract_id="licitacion_2025_02",
        period="202606",
        status=RunStatus.VALIDATED,
        sealed=True,
        complete=True,
        publishable=True,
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


def _sealed_run(tmp_path: Path) -> tuple[RunRepository, Path, RunManifest]:
    repository = RunRepository(tmp_path, tmp_path / "runs")
    paths = repository.create(
        "licitacion_2025_02",
        "202606",
        "202606-20260807T120000Z-abcdef123456",
    )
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
    manifest = _manifest(record)
    repository.seal(paths, manifest)
    return repository, paths.run_dir, manifest


def test_run_repository_is_exclusive_and_verifiable(tmp_path: Path) -> None:
    repository, run_dir, manifest = _sealed_run(tmp_path)

    report = repository.verify_run(run_dir)

    assert report.passed
    assert report.checked_files == 1
    assert repository.load_manifest(run_dir) == manifest
    with pytest.raises(FileExistsError):
        repository.create(manifest.contract_id, manifest.period, manifest.run_id)


def test_verification_detects_tampered_output(tmp_path: Path) -> None:
    repository, run_dir, _ = _sealed_run(tmp_path)
    output = run_dir / "outputs" / "reports" / "result.json"
    output.write_text("tampered\n", encoding="utf-8", newline="\n")

    report = repository.verify_run(run_dir)

    assert report.status == "FAIL"
    assert "outputs/reports/result.json" in report.mismatched_files


def test_zip_verification_and_publication(tmp_path: Path) -> None:
    repository, run_dir, manifest = _sealed_run(tmp_path)
    package = tmp_path / "run.zip"
    with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(item for item in run_dir.rglob("*") if item.is_file()):
            archive.write(path, (Path(manifest.run_id) / path.relative_to(run_dir)).as_posix())

    assert repository.verify_zip(package).passed

    record = PublicationRecord(
        publication_id="pub-202606-001",
        contract_id=manifest.contract_id,
        period=manifest.period,
        run_id=manifest.run_id,
        published_at_utc="2026-08-07T12:05:00+00:00",
        operator="alvaro",
        run_manifest_sha256=sha256_file(run_dir / "run_manifest.json"),
        output_set_sha256=manifest.output_set_sha256,
        files=manifest.files,
    )
    destination = repository.publish(run_dir, record)

    assert repository.verify_run(destination).passed
    assert (destination / "publication_manifest.json").is_file()
    assert (destination.parent / "current.json").is_file()


def test_verification_detects_unexpected_file_after_seal(tmp_path: Path) -> None:
    repository, run_dir, _ = _sealed_run(tmp_path)
    extra = run_dir / "outputs" / "unexpected.txt"
    extra.write_text("not declared\n", encoding="utf-8", newline="\n")

    report = repository.verify_run(run_dir)

    assert report.status == "FAIL"
    assert "outputs/unexpected.txt" in report.unexpected_files


def test_reference_run_verifies_external_source_but_is_not_self_contained(
    tmp_path: Path,
) -> None:
    repository = RunRepository(tmp_path, tmp_path / "runs")
    paths = repository.create("licitacion_2025_02", "202606", "reference-run")
    source = tmp_path / "external.csv"
    source.write_text("a;b\n1;2\n", encoding="utf-8", newline="\n")
    record = RunFileRecord(
        role=FileRole.INPUT,
        logical_path="external/input.csv",
        source_path=source.as_posix(),
        size_bytes=source.stat().st_size,
        sha256=sha256_file(source),
        snapshot_mode=SnapshotMode.REFERENCE,
    )
    base = _manifest(record).model_dump(mode="python")
    base.update(
        status=RunStatus.COMPLETED,
        publishable=False,
        source_set_sha256=_DIGEST,
    )
    options = dict(base["options"])
    options["snapshot_mode"] = SnapshotMode.REFERENCE
    base["options"] = options
    manifest = RunManifest.model_validate(base)
    repository.seal(paths, manifest)

    report = repository.verify_run(paths.run_dir)

    assert report.passed
    assert report.reference_files_checked == 1
    assert report.warnings
    source.write_text("changed\n", encoding="utf-8", newline="\n")
    assert repository.verify_run(paths.run_dir).status == "FAIL"


def test_zip_verification_rejects_unsafe_member_and_size_limit(tmp_path: Path) -> None:
    from licitacion_2025_02.infrastructure.run_repository import ZipVerificationLimits

    repository, run_dir, manifest = _sealed_run(tmp_path)
    package = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(item for item in run_dir.rglob("*") if item.is_file()):
            archive.write(path, (Path(manifest.run_id) / path.relative_to(run_dir)).as_posix())
        archive.writestr("../evil.txt", "evil")

    unsafe_report = repository.verify_zip(package)

    assert unsafe_report.status == "FAIL"
    assert "../evil.txt" in unsafe_report.unsafe_paths

    limited_report = repository.verify_zip(
        package,
        limits=ZipVerificationLimits(max_uncompressed_bytes=1),
    )
    assert limited_report.status == "FAIL"
    assert any("tamaño descomprimido" in error for error in limited_report.errors)


def test_publication_uses_short_staging_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repository, run_dir, manifest = _sealed_run(tmp_path)
    observed: dict[str, object] = {}
    original_mkdtemp = tempfile.mkdtemp

    def tracked_mkdtemp(
        suffix: str | None = None,
        prefix: str | None = None,
        dir: str | Path | None = None,
    ) -> str:
        observed["prefix"] = prefix
        observed["dir"] = Path(dir).resolve() if dir is not None else None
        return str(original_mkdtemp(suffix=suffix, prefix=prefix, dir=dir))

    monkeypatch.setattr(tempfile, "mkdtemp", tracked_mkdtemp)
    record = PublicationRecord(
        publication_id="pub-short-staging",
        contract_id=manifest.contract_id,
        period=manifest.period,
        run_id=manifest.run_id,
        published_at_utc="2026-08-31T21:01:46+00:00",
        operator="alvaro",
        run_manifest_sha256=sha256_file(run_dir / "run_manifest.json"),
        output_set_sha256=manifest.output_set_sha256,
        files=manifest.files,
    )

    destination = repository.publish(run_dir, record)

    assert destination.is_dir()
    assert observed["prefix"] == ".p."
    assert observed["dir"] == (repository.publication_root / "_staging").resolve()
    assert not any((repository.publication_root / "_staging").iterdir())
