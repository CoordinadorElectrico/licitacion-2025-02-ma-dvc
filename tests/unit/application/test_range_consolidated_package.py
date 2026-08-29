"""Pruebas del índice y package consolidado de un rango finalizado."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.application.range_package import RangePackageService
from licitacion_2025_02.application.run_workspace import combined_file_set_hash
from licitacion_2025_02.domain.errors import DataContractError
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
from licitacion_2025_02.infrastructure.run_repository import RunRepository

ROOT = Path(__file__).resolve().parents[3]
_DIGEST = "a" * 64


def _record(run_dir: Path, path: Path) -> RunFileRecord:
    relative = path.relative_to(run_dir).as_posix()
    return RunFileRecord(
        role=FileRole.OUTPUT,
        logical_path=relative,
        stored_path=relative,
        size_bytes=path.stat().st_size,
        sha256=sha256_file(path),
    )


def _run(repository: RunRepository, period: str, *, multiplier: int) -> str:
    run_id = f"{period}-20260829T120000Z-{multiplier:012d}"
    paths = repository.create("licitacion_2025_02", period, run_id)
    summary = paths.outputs / f"dvc_resumen__{period}.json"
    summary.write_text(
        json.dumps(
            {
                "metrics": {
                    "DVC_zona2_usd": str(10 * multiplier),
                    "DVC_zona3_usd": str(20 * multiplier),
                    "DVC_total_usd": str(30 * multiplier),
                    "energia_eq_z2_mwh": str(100 * multiplier),
                    "energia_eq_z3_mwh": str(200 * multiplier),
                    "energia_eq_total_mwh": str(300 * multiplier),
                }
            }
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    cne = paths.outputs / f"dvc_cne_resumen__{period}.csv"
    with cne.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=(
                "concesionaria_id",
                "codigo_contrato_cne",
                "suministrador",
                "energia_equivalente_z2_mwh",
                "energia_equivalente_z3_mwh",
                "energia_equivalente_total_mwh",
                "dvc_z2_usd",
                "dvc_z3_usd",
                "dvc_total_usd",
                "bloques_incluidos",
                "nombres_cortos",
            ),
            delimiter=";",
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerow(
            {
                "concesionaria_id": "EMELCA",
                "codigo_contrato_cne": "2025/02_BS1Z2A_BB_EMELCA",
                "suministrador": "ENEL_GENERACION",
                "energia_equivalente_z2_mwh": str(100 * multiplier),
                "energia_equivalente_z3_mwh": "0",
                "energia_equivalente_total_mwh": str(100 * multiplier),
                "dvc_z2_usd": str(10 * multiplier),
                "dvc_z3_usd": "0",
                "dvc_total_usd": str(10 * multiplier),
                "bloques_incluidos": "A",
                "nombres_cortos": "SUM_EMELCA_A",
            }
        )
    files = (_record(paths.run_dir, summary), _record(paths.run_dir, cne))
    manifest = RunManifest(
        run_id=run_id,
        contract_id="licitacion_2025_02",
        period=period,
        status=RunStatus.COMPLETED,
        sealed=True,
        complete=True,
        publishable=False,
        application_version="0.4.10",
        git=GitMetadata(
            available=True,
            commit="b" * 40,
            short_commit="b" * 12,
            branch="feat/range-package",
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
            started_at_utc=f"2026-{period[-2:]}-28T12:00:00+00:00",
            finished_at_utc=f"2026-{period[-2:]}-28T12:01:00+00:00",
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
    )
    repository.seal(paths, manifest)
    return run_id


def _monthly_result(
    tmp_path: Path,
    period: str,
    run_id: str,
    *,
    multiplier: int,
) -> SimpleNamespace:
    package = tmp_path / "monthly" / period / f"package-{period}.zip"
    package.parent.mkdir(parents=True, exist_ok=True)
    package.write_bytes(f"monthly-package-{period}-{multiplier}".encode())
    return SimpleNamespace(
        status="PASS",
        period=period,
        run_id=run_id,
        publication_path=(tmp_path / "published" / period / run_id).as_posix(),
        package_path=package.as_posix(),
        package_sha256=sha256_file(package),
    )


def test_range_package_consolidates_months_and_cne_and_is_idempotent(tmp_path: Path) -> None:
    project = load_project_configuration(ROOT)
    runs_root = tmp_path / "runs"
    repository = RunRepository(ROOT, runs_root)
    jan_id = _run(repository, "202601", multiplier=1)
    feb_id = _run(repository, "202602", multiplier=2)
    results = (
        _monthly_result(tmp_path, "202601", jan_id, multiplier=1),
        _monthly_result(tmp_path, "202602", feb_id, multiplier=2),
    )
    service = RangePackageService(
        project,
        runs_root=runs_root,
        package_root=tmp_path / "packages",
    )

    created = service.build("202601", "202602", results, batch_id="batch-202601-202602")
    reused = service.build("202601", "202602", results, batch_id="batch-202601-202602")

    assert not created.reused
    assert reused.reused
    assert created.archive == reused.archive
    assert created.archive_sha256 == reused.archive_sha256
    assert created.sidecar.read_text(encoding="utf-8").split()[0] == created.archive_sha256
    assert created.manifest.batch_id == "batch-202601-202602"
    assert [item.period for item in created.manifest.periods] == ["202601", "202602"]

    with zipfile.ZipFile(created.archive) as archive:
        summary_text = archive.read("resumen/resumen_mensual.csv").decode("utf-8")
        summary_rows = list(csv.DictReader(io.StringIO(summary_text), delimiter=";"))
        assert summary_rows[-1]["periodo"] == "TOTAL"
        assert summary_rows[-1]["dvc_total_usd"] == "90"
        assert summary_rows[-1]["energia_equivalente_total_mwh"] == "900"

        cne_text = archive.read("resumen/dvc_cne_consolidado.csv").decode("utf-8")
        cne_rows = list(csv.DictReader(io.StringIO(cne_text), delimiter=";"))
        assert len(cne_rows) == 1
        assert cne_rows[0]["dvc_total_usd"] == "30"
        assert cne_rows[0]["energia_equivalente_total_mwh"] == "300"
        assert cne_rows[0]["bloques_incluidos"] == "A"


def test_range_package_rejects_tampered_monthly_package(tmp_path: Path) -> None:
    project = load_project_configuration(ROOT)
    runs_root = tmp_path / "runs"
    repository = RunRepository(ROOT, runs_root)
    run_id = _run(repository, "202601", multiplier=1)
    result = _monthly_result(tmp_path, "202601", run_id, multiplier=1)
    Path(result.package_path).write_bytes(b"tampered")
    service = RangePackageService(
        project,
        runs_root=runs_root,
        package_root=tmp_path / "packages",
    )

    with pytest.raises(DataContractError, match="SHA-256"):
        service.build("202601", "202601", (result,))
