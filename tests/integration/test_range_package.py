"""Integración del índice y package consolidado de rangos mensuales."""

from __future__ import annotations

import csv
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from licitacion_2025_02.application.project_configuration import ProjectConfiguration
from licitacion_2025_02.application.publication import verify_target
from licitacion_2025_02.application.range_package import (
    RangePackageService,
    verify_range_package,
)
from licitacion_2025_02.domain.errors import DataContractError
from licitacion_2025_02.infrastructure.hashing import sha256_file


@dataclass(frozen=True, slots=True)
class _MonthlyResult:
    status: str
    period: str
    run_id: str
    publication_path: str
    package_path: str
    package_sha256: str


class _Repository:
    def __init__(self, runs: dict[str, Path]) -> None:
        self.runs = runs

    def resolve_run(self, contract_id: str, period: str, run_id: str) -> Path:
        del contract_id, run_id
        return self.runs[period]

    def load_manifest(self, run_dir: Path) -> Any:
        period = run_dir.name.removeprefix("run-")
        return SimpleNamespace(
            lifecycle=SimpleNamespace(
                finished_at_utc=f"{period[:4]}-{period[4:]}-28T12:00:00+00:00"
            )
        )


def _project(tmp_path: Path) -> ProjectConfiguration:
    return cast(
        ProjectConfiguration,
        SimpleNamespace(
            repo_root=tmp_path,
            contract=SimpleNamespace(contract_id="licitacion_2025_02"),
        ),
    )


def _write_month(tmp_path: Path, period: str, index: int) -> tuple[Path, Path]:
    run_dir = tmp_path / "runs" / f"run-{period}"
    outputs = run_dir / "outputs"
    outputs.mkdir(parents=True)
    metrics = {
        "DVC_zona2_usd": str(index * 10),
        "DVC_zona3_usd": str(index * 20),
        "DVC_total_usd": str(index * 30),
        "energia_eq_z2_mwh": str(index * 100),
        "energia_eq_z3_mwh": str(index * 200),
        "energia_eq_total_mwh": str(index * 300),
    }
    (outputs / f"dvc_resumen__{period}.json").write_text(
        json.dumps({"metrics": metrics}, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    cne = outputs / f"dvc_cne_resumen__{period}.csv"
    with cne.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=(
                "concesionaria_id",
                "codigo_contrato_cne",
                "suministrador",
                "energia_equivalente_z2_mwh",
                "energia_equivalente_z3_mwh",
                "dvc_z2_usd",
                "dvc_z3_usd",
                "bloques_incluidos",
                "nombres_cortos",
            ),
            delimiter=";",
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerow(
            {
                "concesionaria_id": "DIST_A",
                "codigo_contrato_cne": "2025/02_Z2_BS1_A",
                "suministrador": "ENEL_GENERACION",
                "energia_equivalente_z2_mwh": str(index * 100),
                "energia_equivalente_z3_mwh": str(index * 200),
                "dvc_z2_usd": str(index * 10),
                "dvc_z3_usd": str(index * 20),
                "bloques_incluidos": "A,B",
                "nombres_cortos": "SUM_A,SUM_B",
            }
        )
    package = tmp_path / "monthly" / f"monthly-{period}.zip"
    package.parent.mkdir(parents=True, exist_ok=True)
    package.write_bytes(f"package-{period}".encode())
    return run_dir, package


def _build_fixture(tmp_path: Path) -> tuple[RangePackageService, tuple[_MonthlyResult, ...]]:
    runs: dict[str, Path] = {}
    results: list[_MonthlyResult] = []
    for index, period in enumerate(("202601", "202602"), start=1):
        run_dir, package = _write_month(tmp_path, period, index)
        runs[period] = run_dir
        results.append(
            _MonthlyResult(
                status="PASS",
                period=period,
                run_id=f"run-{period}",
                publication_path=(tmp_path / "published" / f"run-{period}").as_posix(),
                package_path=package.as_posix(),
                package_sha256=sha256_file(package),
            )
        )
    service = RangePackageService(
        _project(tmp_path),
        runs_root=tmp_path / "runs-root",
        package_root=tmp_path / "packages",
    )
    service.repository = cast(Any, _Repository(runs))
    return service, tuple(results)


def test_range_package_consolidates_months_and_is_verifiable(tmp_path: Path) -> None:
    service, results = _build_fixture(tmp_path)

    built = service.build("202601", "202602", results, batch_id="batch-202601-202602")

    assert built.reused is False
    assert built.manifest.status == "PASS"
    assert built.archive_sha256 == sha256_file(built.archive)
    assert verify_range_package(built.archive).passed
    assert verify_target(built.archive, repo_root=tmp_path).passed

    with zipfile.ZipFile(built.archive) as archive:
        names = set(archive.namelist())
        assert "resumen/resumen_mensual.csv" in names
        assert "resumen/dvc_cne_consolidado.csv" in names
        summary = archive.read("resumen/resumen_mensual.csv").decode("utf-8")
        cne = archive.read("resumen/dvc_cne_consolidado.csv").decode("utf-8")
        packages = archive.read("manifest/packages_mensuales.csv").decode("utf-8")
    assert "TOTAL;;30;60;90;300;600;900" in summary
    assert "DIST_A;2025/02_Z2_BS1_A;ENEL_GENERACION;300;600;900;30;60;90" in cne
    assert "size_bytes" in packages

    reused = service.build("202601", "202602", results, batch_id="batch-202601-202602")
    assert reused.reused is True
    assert reused.archive_sha256 == built.archive_sha256


def test_range_package_rejects_tampered_monthly_package(tmp_path: Path) -> None:
    service, results = _build_fixture(tmp_path)
    Path(results[0].package_path).write_bytes(b"tampered")

    with pytest.raises(DataContractError, match="SHA-256"):
        service.build("202601", "202602", results)


def test_range_package_verification_detects_tampered_sidecar(tmp_path: Path) -> None:
    service, results = _build_fixture(tmp_path)
    built = service.build("202601", "202602", results)
    built.sidecar.write_text(f"{'0' * 64}  {built.archive.name}\n", encoding="utf-8")

    report = verify_range_package(built.archive)

    assert not report.passed
    assert built.sidecar.name in report.mismatched_files
