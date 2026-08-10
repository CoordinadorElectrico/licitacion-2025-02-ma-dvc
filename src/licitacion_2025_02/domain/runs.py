"""Contratos tipados para corridas inmutables, verificación y publicación."""

from __future__ import annotations

from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictRunModel(BaseModel):
    """Base estricta e inmutable para manifests de ejecución."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )


class RunStatus(StrEnum):
    """Estados persistentes de una corrida sellada o en curso."""

    PLANNED = "PLANNED"
    RUNNING = "RUNNING"
    FAILED = "FAILED"
    COMPLETED = "COMPLETED"
    VALIDATED = "VALIDATED"


class SnapshotMode(StrEnum):
    """Política empleada para inmovilizar insumos."""

    CONTENT_STORE = "content_store"
    REFERENCE = "reference"


class FileRole(StrEnum):
    """Rol auditable de un archivo asociado a la corrida."""

    INPUT = "input"
    CONFIGURATION = "configuration"
    TEMPLATE = "template"
    SOURCE = "source"
    ENVIRONMENT = "environment"
    INTERMEDIATE = "intermediate"
    OUTPUT = "output"
    VALIDATION = "validation"
    LOG = "log"


def _validate_portable_relative_path(value: str, field_name: str) -> None:
    if "\\" in value:
        raise ValueError(f"{field_name} debe usar separadores POSIX: {value!r}.")
    path = PurePosixPath(value)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        raise ValueError(f"{field_name} debe ser una ruta relativa segura: {value!r}.")


class RunFileRecord(StrictRunModel):
    """Huella de un archivo fuente o materializado dentro de la corrida."""

    role: FileRole
    logical_path: str = Field(min_length=1)
    stored_path: str | None = None
    source_path: str | None = None
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    snapshot_mode: SnapshotMode | None = None
    stage: str | None = None
    reused_from_run: str | None = None

    @model_validator(mode="after")
    def validate_paths(self) -> Self:
        _validate_portable_relative_path(self.logical_path, "logical_path")
        if self.stored_path is not None:
            _validate_portable_relative_path(self.stored_path, "stored_path")
        if self.snapshot_mode == SnapshotMode.CONTENT_STORE and self.stored_path is None:
            raise ValueError("Un snapshot content_store debe registrar stored_path.")
        if self.snapshot_mode == SnapshotMode.REFERENCE and self.source_path is None:
            raise ValueError("Un snapshot reference debe registrar source_path.")
        return self


class GitMetadata(StrictRunModel):
    """Identidad Git del código que realizó la corrida."""

    available: bool
    commit: str | None = Field(default=None, pattern=r"^[0-9a-f]{7,64}$")
    short_commit: str | None = Field(default=None, pattern=r"^[0-9a-f]{7,16}$")
    branch: str | None = None
    dirty: bool
    status_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    diff_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_git_identity(self) -> Self:
        if self.available and self.commit is None:
            raise ValueError("Git disponible debe registrar commit.")
        if not self.available and (self.commit is not None or self.dirty):
            raise ValueError("Git no disponible no puede declarar commit ni dirty.")
        return self


class RuntimeMetadata(StrictRunModel):
    """Entorno mínimo necesario para comparar y reproducir ejecuciones."""

    operator: str = Field(min_length=1)
    hostname: str = Field(min_length=1)
    platform: str = Field(min_length=1)
    python_version: str = Field(min_length=1)
    python_implementation: str = Field(min_length=1)
    python_executable: str = Field(min_length=1)
    dependency_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    dependency_count: int = Field(ge=0)


class RunOptions(StrictRunModel):
    """Opciones operativas que definieron el alcance de la ejecución."""

    from_stage: str = Field(min_length=1)
    to_stage: str = Field(min_length=1)
    full_run: bool
    dry_run: bool
    force: bool
    resume: bool
    allow_dirty: bool
    snapshot_mode: SnapshotMode
    parent_run_id: str | None = None


class RunLineage(StrictRunModel):
    """Trazabilidad explícita de artefactos reutilizados."""

    parent_run_id: str | None = None
    reused_stages: tuple[str, ...] = ()
    reused_files: tuple[str, ...] = ()


class RunLifecycle(StrictRunModel):
    """Tiempos principales de una corrida."""

    started_at_utc: str
    finished_at_utc: str
    duration_seconds: float = Field(ge=0)
    snapshot_seconds: float = Field(default=0.0, ge=0)
    workflow_seconds: float = Field(default=0.0, ge=0)
    sealing_seconds: float = Field(default=0.0, ge=0)


class RunManifest(StrictRunModel):
    """Manifest final y sellado de una corrida MA/DVC."""

    manifest_schema_version: Literal["1.0.0"] = "1.0.0"
    run_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    contract_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    period: str = Field(pattern=r"^\d{6}$")
    status: RunStatus
    sealed: bool
    complete: bool
    publishable: bool
    application_version: str = Field(min_length=1)
    git: GitMetadata
    runtime: RuntimeMetadata
    options: RunOptions
    lifecycle: RunLifecycle
    lineage: RunLineage = RunLineage()
    configuration_set_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    effective_configuration_set_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_set_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    template_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    input_set_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    output_set_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_versions: dict[str, str]
    files: tuple[RunFileRecord, ...]
    stages: tuple[dict[str, Any], ...] = ()
    metrics: dict[str, Any] = Field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_lifecycle_state(self) -> Self:
        if self.complete and not self.options.full_run:
            raise ValueError("Una corrida parcial no puede declararse completa.")
        if self.status == RunStatus.FAILED:
            if self.complete or self.publishable:
                raise ValueError("Una corrida FAILED no puede ser completa ni publicable.")
            if not self.errors:
                raise ValueError("Una corrida FAILED debe registrar al menos un error.")
        if self.status == RunStatus.VALIDATED and not self.publishable:
            raise ValueError("Una corrida VALIDATED debe quedar marcada como publicable.")
        if self.publishable and (
            self.status != RunStatus.VALIDATED
            or not self.complete
            or not self.sealed
            or self.git.dirty
            or not self.git.available
            or self.options.snapshot_mode != SnapshotMode.CONTENT_STORE
        ):
            raise ValueError(
                "Una corrida publicable debe estar VALIDATED, completa, sellada, "
                "limpia, identificada por Git y con insumos inmovilizados en content_store."
            )
        if self.sealed and not self.files:
            raise ValueError("Una corrida sellada debe registrar archivos.")
        stored_paths = [record.stored_path for record in self.files if record.stored_path]
        if len(stored_paths) != len(set(stored_paths)):
            raise ValueError("El manifest contiene stored_path duplicados.")
        return self


class PublicationRecord(StrictRunModel):
    """Registro inmutable de una publicación explícita."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    status: Literal["PUBLISHED"] = "PUBLISHED"
    publication_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    contract_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    period: str = Field(pattern=r"^\d{6}$")
    run_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    published_at_utc: str
    operator: str = Field(min_length=1)
    run_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    output_set_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    files: tuple[RunFileRecord, ...]
    supersedes_run_id: str | None = None

    @model_validator(mode="after")
    def validate_publication_files(self) -> Self:
        invalid = tuple(
            record.logical_path
            for record in self.files
            if record.role not in {FileRole.OUTPUT, FileRole.VALIDATION}
        )
        if invalid:
            raise ValueError(
                f"Una publicación solo puede declarar outputs y validaciones: {invalid}."
            )
        return self


class VerificationReport(StrictRunModel):
    """Resultado de verificar una corrida o paquete."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    target: str
    status: Literal["PASS", "FAIL"]
    manifest_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    checked_files: int = Field(ge=0)
    checked_bytes: int = Field(default=0, ge=0)
    reference_files_checked: int = Field(default=0, ge=0)
    package_uncompressed_bytes: int | None = Field(default=None, ge=0)
    missing_files: tuple[str, ...] = ()
    mismatched_files: tuple[str, ...] = ()
    unsafe_paths: tuple[str, ...] = ()
    unexpected_files: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        return self.status == "PASS"


__all__ = [
    "FileRole",
    "GitMetadata",
    "PublicationRecord",
    "RunFileRecord",
    "RunLifecycle",
    "RunLineage",
    "RunManifest",
    "RunOptions",
    "RunStatus",
    "RuntimeMetadata",
    "SnapshotMode",
    "VerificationReport",
]
