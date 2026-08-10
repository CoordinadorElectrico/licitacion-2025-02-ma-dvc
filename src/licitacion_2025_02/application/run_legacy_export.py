"""Exportación inmutable y verificable de una corrida canónica al layout v0.3."""

from __future__ import annotations

import csv
import os
import shutil
import tempfile
from pathlib import Path, PurePosixPath
from typing import Literal, Self
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..domain.contract import ZoneId
from ..domain.errors import DataContractError
from ..domain.period import Period, parse_period
from ..domain.runs import RunManifest, VerificationReport
from ..infrastructure.config import write_json_atomic
from ..infrastructure.hashing import sha256_file, sha256_text
from ..infrastructure.run_repository import RunRepository
from .legacy_export import (
    LEGACY_SCHEMA_ID,
    ExportedArtifact,
    LegacyExportSources,
    export_v03_from_sources,
)
from .monthly_workflow import MonthlyWorkflowBuilder
from .project_configuration import ProjectConfiguration, load_project_configuration
from .run_context import utc_now_iso
from .run_validation import validate_sealed_run

EXPORT_MANIFEST_SCHEMA_VERSION = "1.0.0"
EXPORT_MANIFEST_FILENAME = "export_manifest.json"
EXPORT_MANIFEST_SIDECAR = "export_manifest.sha256"


class StrictExportModel(BaseModel):
    """Base estricta e inmutable para manifests de compatibilidad."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )


class LegacyExportArtifactRecord(StrictExportModel):
    """Huella y cardinalidad de un artefacto exportado."""

    artifact: str = Field(min_length=1)
    source_path: str = Field(min_length=1)
    output_path: str = Field(min_length=1)
    rows: int = Field(ge=0)
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    output_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=0)
    source_schema: str = Field(min_length=1)
    target_schema: Literal["v0.3"] = "v0.3"

    @model_validator(mode="after")
    def validate_paths(self) -> Self:
        for field_name, value in (
            ("source_path", self.source_path),
            ("output_path", self.output_path),
        ):
            path = PurePosixPath(value)
            if path.is_absolute() or ".." in path.parts or "\\" in value:
                raise ValueError(f"{field_name} debe ser una ruta POSIX relativa segura.")
        return self


class LegacyExportManifest(StrictExportModel):
    """Manifest sellado de una exportación v2 a v0.3 sin recálculo."""

    manifest_schema_version: Literal["1.0.0"] = "1.0.0"
    target_schema: Literal["v0.3"] = "v0.3"
    contract_id: str = Field(min_length=1)
    period: str = Field(pattern=r"^\d{6}$")
    run_id: str = Field(min_length=1)
    generated_at_utc: str = Field(min_length=1)
    validation_status: Literal["PASS"] = "PASS"
    recalculates_economic_results: Literal[False] = False
    run_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    validation_report_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    output_set_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    artifacts: tuple[LegacyExportArtifactRecord, ...]
    semantic_aliases: dict[str, str]

    @model_validator(mode="after")
    def validate_artifacts(self) -> Self:
        if len(self.artifacts) != 8:
            raise ValueError("La exportación v0.3 debe contener exactamente ocho artefactos.")
        outputs = [item.output_path for item in self.artifacts]
        if len(outputs) != len(set(outputs)):
            raise ValueError("La exportación contiene rutas de salida duplicadas.")
        return self


class LegacyRunExportResult(StrictExportModel):
    """Resultado de crear y verificar una exportación por corrida."""

    status: Literal["PASS", "FAIL"]
    destination: str
    manifest: LegacyExportManifest
    verification: VerificationReport

    @property
    def passed(self) -> bool:
        return self.status == "PASS"


def _safe_relative(value: str) -> PurePosixPath:
    if "\\" in value:
        raise DataContractError(f"Ruta no portable en exportación: {value!r}.")
    path = PurePosixPath(value)
    if path.is_absolute() or not path.parts or ".." in path.parts:
        raise DataContractError(f"Ruta insegura en exportación: {value!r}.")
    return path


def _combined_output_hash(records: tuple[LegacyExportArtifactRecord, ...]) -> str:
    rows = (
        f"{record.artifact}\0{record.output_path}\0{record.rows}\0"
        f"{record.size_bytes}\0{record.output_sha256}"
        for record in sorted(records, key=lambda item: item.output_path)
    )
    return sha256_text("\n".join(rows) + "\n")


def _write_sidecar(path: Path, digest: str, filename: str) -> None:
    destination = path.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".tmp",
        dir=destination.parent,
        text=True,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as file:
            file.write(f"{digest}  {filename}\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _count_csv_rows(path: Path, *, delimiter: str = ";") -> int:
    with path.open("r", encoding="utf-8-sig", newline="", buffering=8 * 1024**2) as file:
        reader = csv.reader(file, delimiter=delimiter)
        try:
            next(reader)
        except StopIteration:
            return 0
        return sum(1 for _ in reader)


def _effective_project(project: ProjectConfiguration, run_dir: Path) -> ProjectConfiguration:
    contract_path = run_dir / "inputs" / "effective" / "config" / "contracts" / "contract.toml"
    if not contract_path.is_file():
        raise FileNotFoundError(f"La corrida no contiene contrato efectivo: {contract_path}.")
    return load_project_configuration(project.repo_root, contract_path=contract_path)


def sources_from_run(
    project: ProjectConfiguration,
    period: str | Period,
    run_dir: Path,
) -> LegacyExportSources:
    """Resuelve los ocho artefactos canónicos dentro de una corrida inmutable."""

    effective = _effective_project(project, run_dir)
    paths = MonthlyWorkflowBuilder(effective, period).paths
    sources = LegacyExportSources(
        ma_z2=paths.ma_by_zone[ZoneId.Z2],
        ma_z3=paths.ma_by_zone[ZoneId.Z3],
        assigned_z2=paths.assigned_withdrawals_by_zone[ZoneId.Z2],
        assigned_z3=paths.assigned_withdrawals_by_zone[ZoneId.Z3],
        purchase_z2=paths.purchase_energy_by_zone[ZoneId.Z2],
        purchase_z3=paths.purchase_energy_by_zone[ZoneId.Z3],
        dvc_interval=paths.dvc_interval,
        dvc_hour=paths.dvc_hour,
    )
    source_paths = (
        sources.ma_z2,
        sources.ma_z3,
        sources.assigned_z2,
        sources.assigned_z3,
        sources.purchase_z2,
        sources.purchase_z3,
        sources.dvc_interval,
        sources.dvc_hour,
    )
    missing = tuple(path for path in source_paths if not path.is_file())
    if missing:
        raise FileNotFoundError(f"Faltan artefactos canónicos en la corrida: {missing}.")
    return sources


def _artifact_records(
    report_artifacts: tuple[ExportedArtifact, ...],
    *,
    run_dir: Path,
    export_dir: Path,
) -> tuple[LegacyExportArtifactRecord, ...]:
    records: list[LegacyExportArtifactRecord] = []
    for item in report_artifacts:
        source = Path(item.source).resolve()
        output = Path(item.output).resolve()
        try:
            source_relative = source.relative_to(run_dir.resolve()).as_posix()
        except ValueError as exc:
            raise DataContractError(f"Fuente fuera de la corrida: {source}.") from exc
        output_relative = output.relative_to(export_dir.resolve()).as_posix()
        records.append(
            LegacyExportArtifactRecord(
                artifact=item.artifact,
                source_path=source_relative,
                output_path=output_relative,
                rows=item.rows,
                source_sha256=item.source_sha256,
                output_sha256=item.output_sha256,
                size_bytes=output.stat().st_size,
                source_schema=item.source_schema,
            )
        )
    return tuple(records)


def export_run_v03(
    project: ProjectConfiguration,
    period: str | Period,
    run_id: str,
    *,
    runs_root: Path | None = None,
    output_dir: Path | None = None,
    delimiter: str = ";",
) -> LegacyRunExportResult:
    """Exporta una corrida VALIDATED y verificada sin recalcular resultados."""

    parsed = parse_period(period)
    repository = RunRepository(project.repo_root, runs_root)
    run_dir = repository.resolve_run(project.contract.contract_id, parsed.yyyymm, run_id)
    manifest: RunManifest = repository.load_manifest(run_dir)
    sealed_validation = validate_sealed_run(
        project,
        parsed,
        run_id,
        runs_root=runs_root,
    )
    if not sealed_validation.passed:
        raise DataContractError(
            "La corrida no supera validación sellada y no puede exportarse: "
            f"{sealed_validation.errors}."
        )

    validation_report = run_dir / "validation" / "validation_report.json"
    if not validation_report.is_file():
        raise FileNotFoundError(f"No existe validation_report.json: {validation_report}.")

    destination = (
        output_dir
        or project.repo_root
        / "exports"
        / LEGACY_SCHEMA_ID
        / manifest.contract_id
        / manifest.period
        / manifest.run_id
    ).resolve()
    if destination.exists():
        raise FileExistsError(f"La exportación inmutable ya existe: {destination}.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.parent / f".tmp-{uuid4().hex}"

    try:
        report = export_v03_from_sources(
            sources_from_run(project, parsed, run_dir),
            parsed,
            temporary,
            delimiter=delimiter,
        )
        records = _artifact_records(
            tuple(report.artifacts),
            run_dir=run_dir,
            export_dir=temporary,
        )
        export_manifest = LegacyExportManifest(
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            generated_at_utc=utc_now_iso(),
            run_manifest_sha256=sha256_file(run_dir / "run_manifest.json"),
            validation_report_sha256=sha256_file(validation_report),
            output_set_sha256=_combined_output_hash(records),
            artifacts=records,
            semantic_aliases={
                "precio_contrato_usd_mwh": (
                    "Alias histórico del layout v0.3. Representa el PCi contractual por "
                    "intervalo; el campo canónico inequívoco es pci_usd_mwh. No corresponde "
                    "a precio_energia_indexado_usd_mwh."
                )
            },
        )
        manifest_path = temporary / EXPORT_MANIFEST_FILENAME
        write_json_atomic(manifest_path, export_manifest.model_dump(mode="json"))
        _write_sidecar(
            temporary / EXPORT_MANIFEST_SIDECAR,
            sha256_file(manifest_path),
            EXPORT_MANIFEST_FILENAME,
        )
        os.replace(temporary, destination)
    except BaseException:
        shutil.rmtree(temporary, ignore_errors=True)
        raise

    verification = verify_legacy_export(destination)
    if not verification.passed:
        raise DataContractError(
            f"La exportación creada no supera verificación: {verification.model_dump(mode='json')}."
        )
    final_manifest = LegacyExportManifest.model_validate_json(
        (destination / EXPORT_MANIFEST_FILENAME).read_bytes()
    )
    return LegacyRunExportResult(
        status="PASS",
        destination=destination.as_posix(),
        manifest=final_manifest,
        verification=verification,
    )


def verify_legacy_export(export_dir: Path) -> VerificationReport:
    """Verifica manifest, sidecar, hashes, filas y archivos inesperados."""

    resolved = export_dir.resolve()
    missing: list[str] = []
    mismatched: list[str] = []
    unsafe: list[str] = []
    unexpected: list[str] = []
    errors: list[str] = []
    checked = 0
    checked_bytes = 0
    manifest_digest: str | None = None
    try:
        manifest_path = resolved / EXPORT_MANIFEST_FILENAME
        sidecar_path = resolved / EXPORT_MANIFEST_SIDECAR
        if not manifest_path.is_file():
            missing.append(EXPORT_MANIFEST_FILENAME)
            raise FileNotFoundError(manifest_path)
        manifest_digest = sha256_file(manifest_path)
        manifest = LegacyExportManifest.model_validate_json(manifest_path.read_bytes())
        if not sidecar_path.is_file():
            missing.append(EXPORT_MANIFEST_SIDECAR)
        else:
            tokens = sidecar_path.read_text(encoding="utf-8").split()
            if not tokens or tokens[0] != manifest_digest:
                mismatched.append(EXPORT_MANIFEST_FILENAME)

        expected = {EXPORT_MANIFEST_FILENAME, EXPORT_MANIFEST_SIDECAR}
        for record in manifest.artifacts:
            artifact_relative = _safe_relative(record.output_path)
            expected.add(artifact_relative.as_posix())
            path = resolved.joinpath(*artifact_relative.parts)
            if path.is_symlink() or not path.resolve().is_relative_to(resolved):
                unsafe.append(record.output_path)
                continue
            if not path.is_file():
                missing.append(record.output_path)
                continue
            checked += 1
            checked_bytes += path.stat().st_size
            if path.stat().st_size != record.size_bytes:
                mismatched.append(record.output_path)
                continue
            if sha256_file(path) != record.output_sha256:
                mismatched.append(record.output_path)
                continue
            if _count_csv_rows(path) != record.rows:
                mismatched.append(record.output_path)

        if _combined_output_hash(manifest.artifacts) != manifest.output_set_sha256:
            mismatched.append("output_set_sha256")

        for path in sorted(item for item in resolved.rglob("*") if item.is_file()):
            candidate_relative = path.relative_to(resolved).as_posix()
            if path.is_symlink() or not path.resolve().is_relative_to(resolved):
                unsafe.append(candidate_relative)
            elif candidate_relative not in expected:
                unexpected.append(candidate_relative)
    except (OSError, ValueError, DataContractError) as exc:
        errors.append(str(exc))

    passed = not (missing or mismatched or unsafe or unexpected or errors)
    return VerificationReport(
        target=resolved.as_posix(),
        status="PASS" if passed else "FAIL",
        manifest_sha256=manifest_digest,
        checked_files=checked,
        checked_bytes=checked_bytes,
        missing_files=tuple(sorted(set(missing))),
        mismatched_files=tuple(sorted(set(mismatched))),
        unsafe_paths=tuple(sorted(set(unsafe))),
        unexpected_files=tuple(sorted(set(unexpected))),
        errors=tuple(errors),
    )


__all__ = [
    "EXPORT_MANIFEST_FILENAME",
    "EXPORT_MANIFEST_SCHEMA_VERSION",
    "LegacyExportArtifactRecord",
    "LegacyExportManifest",
    "LegacyRunExportResult",
    "export_run_v03",
    "sources_from_run",
    "verify_legacy_export",
]
