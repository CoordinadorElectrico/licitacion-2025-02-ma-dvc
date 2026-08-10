"""Contrato tipado del paquete oficial mensual MA/DVC."""

from __future__ import annotations

from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class PackageFileRole(StrEnum):
    """Rol externo de un archivo incluido en el paquete oficial."""

    DOCUMENTATION = "documentation"
    REPORT = "report"
    DATA = "data"
    VALIDATION = "validation"
    METADATA = "metadata"
    CONFIGURATION = "configuration"
    SCHEMA = "schema"
    SOFTWARE = "software"


_PROHIBITED_SEGMENTS = {
    ".git",
    ".venv",
    "__pycache__",
    "legacy",
    "_benchmarks",
    "_comparaciones",
    "_entrega_cne",
    "_runs",
    "backups",
    "respaldos",
}


def _portable_package_path(value: str) -> str:
    path = PurePosixPath(value)
    windows_absolute = len(value) >= 3 and value[1:3] == ":/"
    if not value or path.is_absolute() or windows_absolute or "\\" in value or ".." in path.parts:
        raise ValueError(f"Ruta no portable dentro del paquete: {value!r}.")
    forbidden = {part.casefold() for part in path.parts} & _PROHIBITED_SEGMENTS
    if path.parts and path.parts[0].casefold() == "runs":
        forbidden.add("runs")
    if forbidden:
        raise ValueError(
            f"El paquete contiene un segmento prohibido: {sorted(forbidden)} en {value!r}."
        )
    return path.as_posix()


class StrictPackageModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ExternalPackagePolicy(StrictPackageModel):
    """Política única de publicación externa."""

    source: Literal["published_immutable_run"] = "published_immutable_run"
    require_current_publication: Literal[True] = True
    require_validated: Literal[True] = True
    require_clean_packager_git: Literal[True] = True
    single_package_only: Literal[True] = True
    include_raw_inputs: Literal[False] = False
    include_personal_paths: Literal[False] = False
    include_legacy: Literal[False] = False
    include_git_directory: Literal[False] = False
    include_virtual_environment: Literal[False] = False


class ExternalPackageContents(StrictPackageModel):
    """Contenido obligatorio del único paquete oficial."""

    include_official_report: Literal[True] = True
    include_canonical_ma_15min: Literal[True] = True
    include_canonical_dvc_15min: Literal[True] = True
    include_canonical_dvc_hourly: Literal[True] = True
    include_reporting_aggregates: Literal[True] = True
    include_validation_summary: Literal[True] = True
    include_input_hash_manifest: Literal[True] = True
    include_source_configuration: Literal[True] = True
    include_json_schemas: Literal[True] = True
    include_wheel: Literal[True] = True
    include_source_archive: Literal[True] = True
    include_lockfile: Literal[True] = True
    include_requirements: Literal[True] = True
    include_spdx_sbom: Literal[True] = True


class ExternalPackageSecurity(StrictPackageModel):
    """Límites de seguridad declarativos del paquete."""

    max_files: int = Field(gt=0)
    max_uncompressed_gib: int = Field(gt=0)
    max_member_gib: int = Field(gt=0)
    max_compression_ratio: float = Field(gt=0)
    scan_text_for_personal_paths: Literal[True] = True


class ExternalPackageConfig(StrictPackageModel):
    """Configuración tipada del único paquete oficial mensual."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    package_type: Literal["official_monthly_ma_dvc"] = "official_monthly_ma_dvc"
    output_root: str
    archive_name_template: str
    report_name_template: str
    policy: ExternalPackagePolicy
    contents: ExternalPackageContents
    security: ExternalPackageSecurity

    @model_validator(mode="after")
    def validate_templates(self) -> Self:
        _portable_package_path(self.output_root)
        archive_fields = {"{contract_id}", "{yyyymm}", "{run_id}"}
        if not all(field in self.archive_name_template for field in archive_fields):
            raise ValueError("archive_name_template debe incluir contract_id, yyyymm y run_id.")
        if not self.archive_name_template.endswith(".zip"):
            raise ValueError("archive_name_template debe terminar en .zip.")
        if (
            "{contract_id}" not in self.report_name_template
            or "{yyyymm}" not in self.report_name_template
        ):
            raise ValueError("report_name_template debe incluir contract_id y yyyymm.")
        if not self.report_name_template.endswith(".xlsx"):
            raise ValueError("report_name_template debe terminar en .xlsx.")
        return self


class OfficialPackageFile(StrictPackageModel):
    """Huella y semántica de un archivo externo."""

    path: str = Field(min_length=1)
    role: PackageFileRole
    media_type: str = Field(min_length=1)
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    description: str = Field(min_length=1)
    schema_id: str | None = None
    rows: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def validate_path(self) -> Self:
        _portable_package_path(self.path)
        return self


class OfficialPackageManifest(StrictPackageModel):
    """Manifest autocontenido del único paquete oficial mensual."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    package_type: Literal["official_monthly_ma_dvc"] = "official_monthly_ma_dvc"
    status: Literal["OFFICIAL"] = "OFFICIAL"
    package_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    contract_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    tender_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    period: str = Field(pattern=r"^\d{6}$")
    run_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    publication_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    published_at_utc: str = Field(min_length=1)
    application_version: str = Field(min_length=1)
    git_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    run_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    publication_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_output_set_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    package_content_set_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    methodology: dict[str, Any]
    units: dict[str, str]
    sign_convention: dict[str, str]
    economic_summary: dict[str, Any]
    validation_summary: dict[str, Any]
    software: dict[str, Any]
    source_inputs_manifest: str
    archive_sha256_sidecar: str
    files: tuple[OfficialPackageFile, ...]

    @model_validator(mode="after")
    def validate_manifest(self) -> Self:
        _portable_package_path(self.source_inputs_manifest)
        _portable_package_path(self.archive_sha256_sidecar)
        paths = [record.path for record in self.files]
        if len(paths) != len(set(paths)):
            raise ValueError("El manifest del paquete contiene rutas duplicadas.")
        if not self.files:
            raise ValueError("El paquete oficial debe contener archivos.")
        required_roles = {
            PackageFileRole.DOCUMENTATION,
            PackageFileRole.REPORT,
            PackageFileRole.DATA,
            PackageFileRole.VALIDATION,
            PackageFileRole.METADATA,
            PackageFileRole.CONFIGURATION,
            PackageFileRole.SCHEMA,
            PackageFileRole.SOFTWARE,
        }
        present = {record.role for record in self.files}
        missing = required_roles - present
        if missing:
            raise ValueError(f"Faltan roles obligatorios en el paquete: {sorted(missing)}.")
        return self


__all__ = [
    "ExternalPackageConfig",
    "ExternalPackageContents",
    "ExternalPackagePolicy",
    "ExternalPackageSecurity",
    "OfficialPackageFile",
    "OfficialPackageManifest",
    "PackageFileRole",
]
