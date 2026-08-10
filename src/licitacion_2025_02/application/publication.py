"""Verificación y publicación explícita de corridas selladas."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from ..domain.errors import DataContractError
from ..domain.period import Period, parse_period
from ..domain.runs import FileRole, PublicationRecord, VerificationReport
from ..infrastructure.hashing import sha256_file
from ..infrastructure.package_io import verify_official_package
from ..infrastructure.run_repository import RunRepository
from .project_configuration import ProjectConfiguration
from .run_context import utc_now_iso
from .run_validation import validate_sealed_run


def verify_target(
    target: Path,
    *,
    repo_root: Path | None = None,
) -> VerificationReport:
    """Verifica una corrida, publicación, exportación compatible o ZIP."""

    resolved = target.resolve()
    repository = RunRepository((repo_root or Path.cwd()).resolve())
    if resolved.is_dir():
        if (resolved / "manifest" / "package_manifest.json").is_file():
            return verify_official_package(resolved)
        if (resolved / "export_manifest.json").is_file():
            from .run_legacy_export import verify_legacy_export

            return verify_legacy_export(resolved)
        return repository.verify_run(resolved)
    if resolved.is_file() and resolved.suffix.lower() == ".zip":
        try:
            with zipfile.ZipFile(resolved) as archive:
                if "manifest/package_manifest.json" in archive.namelist():
                    return verify_official_package(resolved)
        except zipfile.BadZipFile:
            pass
        return repository.verify_zip(resolved)
    raise ValueError("El objetivo debe ser una carpeta de corrida o un archivo ZIP.")


def publish_run(
    project: ProjectConfiguration,
    period: str | Period,
    run_id: str,
    *,
    runs_root: Path | None = None,
) -> tuple[PublicationRecord, Path]:
    """Publica una corrida VALIDATED verificada y conserva la corrida original."""

    parsed = parse_period(period)
    repository = RunRepository(project.repo_root, runs_root)
    run_dir = repository.resolve_run(
        project.contract.contract_id,
        parsed.yyyymm,
        run_id,
    )
    manifest = repository.load_manifest(run_dir)
    if not manifest.publishable:
        raise DataContractError(
            "La corrida no está marcada como publicable. Debe ser completa, "
            "VALIDATED, limpia y con snapshot content_store."
        )
    validation = validate_sealed_run(
        project,
        parsed,
        run_id,
        runs_root=runs_root,
    )
    if not validation.passed:
        raise DataContractError(
            "La corrida no supera la validación sellada y no puede publicarse: "
            f"{validation.to_dict()}."
        )

    current_path = (
        repository.publication_root / manifest.contract_id / manifest.period / "current.json"
    )
    supersedes: str | None = None
    if current_path.is_file():
        try:
            current = json.loads(current_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            current = {}
        if isinstance(current, dict):
            value = current.get("run_id")
            supersedes = str(value) if value else None

    published_at = utc_now_iso()
    timestamp_id = (
        published_at.replace("-", "").replace(":", "").replace("+0000", "Z").replace("+00:00", "Z")
    )
    publication_id = f"{manifest.period}-{timestamp_id}"
    publication_files = tuple(
        record for record in manifest.files if record.role in {FileRole.OUTPUT, FileRole.VALIDATION}
    )
    record = PublicationRecord(
        publication_id=publication_id,
        contract_id=manifest.contract_id,
        period=manifest.period,
        run_id=manifest.run_id,
        published_at_utc=published_at,
        operator=manifest.runtime.operator,
        run_manifest_sha256=sha256_file(run_dir / "run_manifest.json"),
        output_set_sha256=manifest.output_set_sha256,
        files=publication_files,
        supersedes_run_id=supersedes,
    )
    destination = repository.publish(run_dir, record)
    published_verification = repository.verify_run(destination)
    if not published_verification.passed:
        raise DataContractError(
            "La publicación creada no supera verificación: "
            f"{published_verification.model_dump(mode='json')}."
        )
    return record, destination


__all__ = ["publish_run", "verify_target"]
