"""Pruebas del catálogo humano, aliases y apertura segura de artefactos."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from licitacion_2025_02.application.project_configuration import ProjectConfiguration
from licitacion_2025_02.application.run_catalog import (
    RunCatalogService,
    _lifecycle_values,
    _load_dvc_total,
)
from licitacion_2025_02.domain.errors import DataContractError
from licitacion_2025_02.domain.packages import (
    OfficialPackageFile,
    OfficialPackageManifest,
    PackageFileRole,
)


class _Repository:
    def __init__(self, runs_root: Path, manifests: dict[str, Any]) -> None:
        self.runs_root = runs_root
        self.publication_root = runs_root / "_published"
        self.manifests = manifests

    def list_runs(self, contract_id: str, period: str) -> tuple[Path, ...]:
        root = self.runs_root / contract_id / period
        return tuple(sorted((path for path in root.iterdir() if path.is_dir()), reverse=True))

    def load_manifest(self, run_dir: Path) -> Any:
        return self.manifests[run_dir.name]

    def resolve_run(self, contract_id: str, period: str, run_id: str) -> Path:
        path = self.runs_root / contract_id / period / run_id
        if not path.is_dir():
            raise FileNotFoundError(path)
        return path


class _Lifecycle:
    def state(self, period: str, run_id: str) -> Any:
        del period, run_id
        return SimpleNamespace(
            economic=None,
            performance=None,
            eligibility=None,
            publication=None,
            package=None,
        )


def _project(tmp_path: Path) -> ProjectConfiguration:
    return cast(
        ProjectConfiguration,
        SimpleNamespace(
            repo_root=tmp_path,
            contract=SimpleNamespace(contract_id="licitacion_2025_02"),
        ),
    )


def _manifest(run_id: str, *, sealed: bool = True) -> Any:
    return SimpleNamespace(
        run_id=run_id,
        contract_id="licitacion_2025_02",
        period="202606",
        sealed=sealed,
        publishable=False,
        application_version="0.4.10",
        status=SimpleNamespace(value="COMPLETED"),
        git=SimpleNamespace(commit="a" * 40),
        lifecycle=SimpleNamespace(
            finished_at_utc="2026-08-29T12:00:00+00:00",
            duration_seconds=60.0,
        ),
    )


def _catalog(tmp_path: Path) -> tuple[RunCatalogService, str, str]:
    contract_id = "licitacion_2025_02"
    period = "202606"
    runs_root = tmp_path / "runs"
    old_id = "202606-20260829T110000Z-old000000001"
    new_id = "202606-20260829T120000Z-new000000001"
    manifests = {old_id: _manifest(old_id), new_id: _manifest(new_id)}
    for run_id in manifests:
        outputs = runs_root / contract_id / period / run_id / "outputs"
        outputs.mkdir(parents=True)
        (outputs / f"dvc_resumen__{period}.json").write_text(
            json.dumps({"metrics": {"DVC_total_usd": "123.45"}}) + "\n",
            encoding="utf-8",
        )
        (outputs / f"dvc_cne_resumen__{period}.csv").write_text(
            "concesionaria_id;dvc_total_usd\nDIST_A;123.45\n",
            encoding="utf-8",
        )
        (outputs / "DVC_tecnico.xlsx").write_bytes(b"xlsx")
        (runs_root / contract_id / period / run_id / "run_manifest.json").write_text(
            "{}\n", encoding="utf-8"
        )
    current = runs_root / "_published" / contract_id / period / "current.json"
    current.parent.mkdir(parents=True)
    current.write_text(json.dumps({"run_id": old_id}) + "\n", encoding="utf-8")

    service = RunCatalogService(_project(tmp_path), runs_root=runs_root)
    cast(Any, service).repository = _Repository(runs_root, manifests)
    cast(Any, service).lifecycle = _Lifecycle()
    return service, old_id, new_id


def test_catalog_refreshes_portable_aliases_and_lists_human_fields(tmp_path: Path) -> None:
    service, old_id, new_id = _catalog(tmp_path)

    index = service.refresh_aliases("2026-06")
    selected = service.use("202606", old_id)
    entries = service.list_entries("202606")

    assert index.latest == new_id
    assert index.current == new_id
    assert index.published == old_id
    assert selected.current == old_id
    assert service.resolve("202606", "latest") == new_id
    assert service.resolve("202606", "published") == old_id
    assert service.aliases.path(service.contract_id, "202606").is_file()
    assert not service.aliases.path(service.contract_id, "202606").is_symlink()
    assert [entry.run_id for entry in entries] == [new_id, old_id]
    assert entries[0].dvc_total_usd == "123.45"
    assert entries[1].aliases == ("current", "published")
    assert service.artifact_path("202606", "current", "technical").name == "DVC_tecnico.xlsx"


def test_catalog_rejects_unsealed_run_as_operational_selector(tmp_path: Path) -> None:
    service, _, new_id = _catalog(tmp_path)
    cast(Any, service).repository.manifests[new_id] = _manifest(new_id, sealed=False)

    with pytest.raises(DataContractError, match="no está sellada"):
        service.resolve("202606", new_id)


def _official_package(path: Path, *, tamper_report: bool = False) -> bytes:
    roles = (
        PackageFileRole.DOCUMENTATION,
        PackageFileRole.REPORT,
        PackageFileRole.DATA,
        PackageFileRole.VALIDATION,
        PackageFileRole.METADATA,
        PackageFileRole.CONFIGURATION,
        PackageFileRole.SCHEMA,
        PackageFileRole.SOFTWARE,
    )
    payloads: dict[str, bytes] = {}
    records: list[OfficialPackageFile] = []
    for index, role in enumerate(roles):
        suffix = ".xlsx" if role is PackageFileRole.REPORT else ".txt"
        name = f"contenido/{index:02d}-{role.value}{suffix}"
        payload = b"official-report" if role is PackageFileRole.REPORT else role.value.encode()
        payloads[name] = payload
        records.append(
            OfficialPackageFile(
                path=name,
                role=role,
                media_type="application/octet-stream",
                size_bytes=len(payload),
                sha256=hashlib.sha256(payload).hexdigest(),
                description=role.value,
            )
        )
    manifest = OfficialPackageManifest(
        package_id="package-202606",
        contract_id="licitacion_2025_02",
        tender_id="licitacion_2025_02",
        period="202606",
        run_id="run-202606",
        publication_id="publication-202606",
        published_at_utc="2026-08-29T12:00:00+00:00",
        application_version="0.4.10",
        git_commit="a" * 40,
        run_manifest_sha256="b" * 64,
        publication_manifest_sha256="c" * 64,
        source_output_set_sha256="d" * 64,
        package_content_set_sha256="e" * 64,
        methodology={},
        units={},
        sign_convention={},
        economic_summary={},
        validation_summary={},
        software={},
        source_inputs_manifest="manifest/source_inputs.json",
        archive_sha256_sidecar="package.zip.sha256",
        files=tuple(records),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest/package_manifest.json", manifest.model_dump_json())
        for name, payload in payloads.items():
            if tamper_report and name.endswith("report.xlsx"):
                payload = b"tampered"
            archive.writestr(name, payload)
    return b"official-report"


def test_official_report_is_extracted_once_and_hash_verified(tmp_path: Path) -> None:
    package = tmp_path / "packages" / "official.zip"
    expected = _official_package(package)

    first = RunCatalogService._extract_official_report(package)
    second = RunCatalogService._extract_official_report(package)

    assert first == second
    assert first.read_bytes() == expected
    assert "_opened" in first.parts


def test_official_report_extraction_rejects_tampering(tmp_path: Path) -> None:
    package = tmp_path / "packages" / "official.zip"
    _official_package(package, tamper_report=True)

    with pytest.raises(DataContractError, match="no coincide"):
        RunCatalogService._extract_official_report(package)


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (
            SimpleNamespace(
                economic=None,
                performance=None,
                eligibility=None,
                publication=None,
                package=SimpleNamespace(
                    record=SimpleNamespace(status=SimpleNamespace(value="VERIFIED"))
                ),
            ),
            "completed",
        ),
        (
            SimpleNamespace(
                economic=None,
                performance=None,
                eligibility=None,
                publication=object(),
                package=None,
            ),
            "package",
        ),
        (
            SimpleNamespace(
                economic=None,
                performance=None,
                eligibility=SimpleNamespace(
                    record=SimpleNamespace(
                        accepted=True,
                        status=SimpleNamespace(value="ELIGIBLE"),
                    )
                ),
                publication=None,
                package=None,
            ),
            "publish",
        ),
        (
            SimpleNamespace(
                economic=None,
                performance=None,
                eligibility=None,
                publication=None,
                package=None,
            ),
            "validate_economic",
        ),
        (
            SimpleNamespace(
                economic=SimpleNamespace(
                    record=SimpleNamespace(status=SimpleNamespace(value="FAIL"))
                ),
                performance=None,
                eligibility=None,
                publication=None,
                package=None,
            ),
            "resolve_economic_validation",
        ),
        (
            SimpleNamespace(
                economic=SimpleNamespace(
                    record=SimpleNamespace(status=SimpleNamespace(value="PASS"))
                ),
                performance=None,
                eligibility=None,
                publication=None,
                package=None,
            ),
            "assess_performance",
        ),
        (
            SimpleNamespace(
                economic=SimpleNamespace(
                    record=SimpleNamespace(status=SimpleNamespace(value="PASS"))
                ),
                performance=SimpleNamespace(
                    record=SimpleNamespace(status=SimpleNamespace(value="FAIL"))
                ),
                eligibility=None,
                publication=None,
                package=None,
            ),
            "reevaluate_performance",
        ),
        (
            SimpleNamespace(
                economic=SimpleNamespace(
                    record=SimpleNamespace(status=SimpleNamespace(value="PASS"))
                ),
                performance=SimpleNamespace(
                    record=SimpleNamespace(status=SimpleNamespace(value="PASS"))
                ),
                eligibility=None,
                publication=None,
                package=None,
            ),
            "decide_publication_eligibility",
        ),
    ],
)
def test_lifecycle_next_action_covers_operational_states(
    state: Any,
    expected: str,
) -> None:
    assert _lifecycle_values(cast(Any, state))["next_action"] == expected


def test_catalog_discovery_serialization_and_missing_artifacts(tmp_path: Path) -> None:
    service, old_id, new_id = _catalog(tmp_path)
    (service.repository.runs_root / service.contract_id / "not-a-period").mkdir()

    assert service.discover_periods() == ("202606",)
    entries = service.list_entries("202606")
    assert entries[0].to_dict()["aliases"] == ["latest", "current"]
    run_dir = entries[0].artifacts.to_dict()["run_dir"]
    assert run_dir is not None
    assert run_dir.endswith(new_id)

    with pytest.raises(ValueError, match="Artefacto no soportado"):
        service.artifact_path("202606", old_id, "desconocido")
    with pytest.raises(FileNotFoundError, match="no registra el artefacto"):
        service.artifact_path("202606", old_id, "package")
    with pytest.raises(FileNotFoundError, match="no registra un package oficial"):
        service.artifact_path("202606", old_id, "official")


def test_dvc_total_reader_rejects_missing_or_malformed_summaries(tmp_path: Path) -> None:
    period = "202606"
    outputs = tmp_path / "outputs"

    assert _load_dvc_total(tmp_path, period) is None

    outputs.mkdir()
    summary = outputs / f"dvc_resumen__{period}.json"
    summary.write_text("{", encoding="utf-8")
    assert _load_dvc_total(tmp_path, period) is None

    summary.write_text("[]\n", encoding="utf-8")
    assert _load_dvc_total(tmp_path, period) is None

    summary.write_text(json.dumps({"metrics": []}) + "\n", encoding="utf-8")
    assert _load_dvc_total(tmp_path, period) is None

    summary.write_text(json.dumps({"metrics": {}}) + "\n", encoding="utf-8")
    assert _load_dvc_total(tmp_path, period) is None
