"""Pruebas del contrato del paquete oficial."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from licitacion_2025_02.domain.packages import (
    ExternalPackageConfig,
    OfficialPackageFile,
    OfficialPackageManifest,
    PackageFileRole,
)

_DIGEST = "a" * 64


def _file(role: PackageFileRole, path: str) -> OfficialPackageFile:
    return OfficialPackageFile(
        path=path,
        role=role,
        media_type="application/octet-stream",
        size_bytes=1,
        sha256=_DIGEST,
        description="test",
    )


def test_package_file_rejects_personal_or_legacy_paths() -> None:
    with pytest.raises(ValidationError):
        _file(PackageFileRole.DATA, "C:/Users/operator/data.csv")
    with pytest.raises(ValidationError):
        _file(PackageFileRole.DATA, "software/legacy/tool.py")


def test_package_manifest_requires_external_roles() -> None:
    files = tuple(
        _file(role, f"{role.value}/file-{index}.bin")
        for index, role in enumerate(
            (
                PackageFileRole.DOCUMENTATION,
                PackageFileRole.REPORT,
                PackageFileRole.DATA,
                PackageFileRole.VALIDATION,
                PackageFileRole.METADATA,
                PackageFileRole.CONFIGURATION,
                PackageFileRole.SCHEMA,
                PackageFileRole.SOFTWARE,
            )
        )
    )
    manifest = OfficialPackageManifest(
        package_id="official-test",
        contract_id="licitacion_2025_02",
        tender_id="licitacion_2025_02",
        period="202606",
        run_id="run-1",
        publication_id="pub-1",
        published_at_utc="2026-08-10T12:00:00+00:00",
        application_version="0.4.0",
        git_commit="b" * 40,
        run_manifest_sha256=_DIGEST,
        publication_manifest_sha256=_DIGEST,
        source_output_set_sha256=_DIGEST,
        package_content_set_sha256=_DIGEST,
        methodology={},
        units={},
        sign_convention={},
        economic_summary={},
        validation_summary={},
        software={},
        source_inputs_manifest="metadata/input_manifest.json",
        archive_sha256_sidecar="package.zip.sha256",
        files=files,
    )
    assert manifest.status == "OFFICIAL"


def test_external_package_config_enforces_single_package_policy() -> None:
    payload = {
        "schema_version": "1.0.0",
        "package_type": "official_monthly_ma_dvc",
        "output_root": "packages/official",
        "archive_name_template": ("MA_DVC__{contract_id}__{yyyymm}__{run_id}.zip"),
        "report_name_template": ("Informe_Oficial_MA_DVC__{contract_id}__{yyyymm}.xlsx"),
        "policy": {
            "source": "published_immutable_run",
            "require_current_publication": True,
            "require_validated": True,
            "require_clean_packager_git": True,
            "single_package_only": True,
            "include_raw_inputs": False,
            "include_personal_paths": False,
            "include_legacy": False,
            "include_git_directory": False,
            "include_virtual_environment": False,
        },
        "contents": {
            "include_official_report": True,
            "include_canonical_ma_15min": True,
            "include_canonical_dvc_15min": True,
            "include_canonical_dvc_hourly": True,
            "include_reporting_aggregates": True,
            "include_validation_summary": True,
            "include_input_hash_manifest": True,
            "include_source_configuration": True,
            "include_json_schemas": True,
            "include_wheel": True,
            "include_source_archive": True,
            "include_lockfile": True,
            "include_requirements": True,
            "include_spdx_sbom": True,
        },
        "security": {
            "max_files": 50000,
            "max_uncompressed_gib": 50,
            "max_member_gib": 20,
            "max_compression_ratio": 2000.0,
            "scan_text_for_personal_paths": True,
        },
    }
    config = ExternalPackageConfig.model_validate(payload)
    assert config.policy.single_package_only is True
    with pytest.raises(ValidationError):
        ExternalPackageConfig.model_validate(payload | {"audience": "cne"})


def test_package_file_allows_schema_runs_namespace() -> None:
    record = _file(PackageFileRole.SCHEMA, "schemas/runs/run_manifest_v1.schema.json")
    assert record.path == "schemas/runs/run_manifest_v1.schema.json"


def test_external_package_config_enforces_single_safe_package() -> None:
    config = ExternalPackageConfig.model_validate(
        {
            "schema_version": "1.0.0",
            "package_type": "official_monthly_ma_dvc",
            "output_root": "packages/official",
            "archive_name_template": "MA_DVC__{contract_id}__{yyyymm}__{run_id}.zip",
            "report_name_template": "Informe__{contract_id}__{yyyymm}.xlsx",
            "policy": {
                "source": "published_immutable_run",
                "require_current_publication": True,
                "require_validated": True,
                "require_clean_packager_git": True,
                "single_package_only": True,
                "include_raw_inputs": False,
                "include_personal_paths": False,
                "include_legacy": False,
                "include_git_directory": False,
                "include_virtual_environment": False,
            },
            "contents": {
                "include_official_report": True,
                "include_canonical_ma_15min": True,
                "include_canonical_dvc_15min": True,
                "include_canonical_dvc_hourly": True,
                "include_reporting_aggregates": True,
                "include_validation_summary": True,
                "include_input_hash_manifest": True,
                "include_source_configuration": True,
                "include_json_schemas": True,
                "include_wheel": True,
                "include_source_archive": True,
                "include_lockfile": True,
                "include_requirements": True,
                "include_spdx_sbom": True,
            },
            "security": {
                "max_files": 50_000,
                "max_uncompressed_gib": 50,
                "max_member_gib": 20,
                "max_compression_ratio": 2_000.0,
                "scan_text_for_personal_paths": True,
            },
        }
    )
    assert config.policy.single_package_only is True
    assert config.policy.include_raw_inputs is False
