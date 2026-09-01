"""Repositorio filesystem para corridas inmutables y publicaciones."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import stat
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import IO, Any

from ..domain.errors import DataContractError, ExecutionError
from ..domain.lifecycle import PublicationEligibilityDecision
from ..domain.runs import (
    FileRole,
    PublicationRecord,
    RunFileRecord,
    RunManifest,
    SnapshotMode,
    VerificationReport,
)
from .config import write_json_atomic
from .hashing import fingerprint_file, sha256_file

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
_METADATA_FILES = {
    "publication_eligibility.json",
    "publication_manifest.json",
    "run_manifest.json",
    "run_manifest.sha256",
}
_CHUNK_BYTES = 4 * 1024 * 1024


def _safe_segment(value: str, field_name: str) -> str:
    normalized = value.strip()
    if not _SAFE_SEGMENT.fullmatch(normalized) or normalized in {".", ".."}:
        raise ValueError(f"{field_name} inseguro: {value!r}.")
    return normalized


def _safe_member(name: str) -> bool:
    member = PurePosixPath(name)
    return (
        not member.is_absolute()
        and bool(member.parts)
        and ".." not in member.parts
        and "\\" not in name
    )


def _stream_sha256(file: IO[bytes]) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    while chunk := file.read(_CHUNK_BYTES):
        digest.update(chunk)
        size += len(chunk)
    return digest.hexdigest(), size


def _is_zip_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0o170000
    return mode == stat.S_IFLNK


@dataclass(frozen=True, slots=True)
class ZipVerificationLimits:
    """Límites conservadores contra ZIP bombs y paquetes maliciosos."""

    max_files: int = 250_000
    max_uncompressed_bytes: int = 500 * 1024**3
    max_member_bytes: int = 200 * 1024**3
    max_manifest_bytes: int = 16 * 1024**2
    max_compression_ratio: float = 2_000.0


@dataclass(frozen=True, slots=True)
class RunPaths:
    """Rutas convencionales de una corrida."""

    run_dir: Path
    inputs: Path
    snapshots: Path
    source: Path
    effective: Path
    intermediate: Path
    outputs: Path
    logs: Path
    validation: Path
    internal: Path
    state: Path
    lock: Path
    manifest: Path
    manifest_sha256: Path


class RunRepository:
    """Crea, sella, verifica y publica corridas sin sobrescritura."""

    def __init__(self, repo_root: Path, runs_root: Path | None = None) -> None:
        self.repo_root = repo_root.resolve()
        self.runs_root = (runs_root or self.repo_root / "runs").resolve()
        self.object_store_root = self.runs_root / "_objects" / "sha256"
        self.publication_root = self.runs_root / "_published"

    def paths(self, contract_id: str, period: str, run_id: str) -> RunPaths:
        run_dir = (
            self.runs_root
            / _safe_segment(contract_id, "contract_id")
            / _safe_segment(period, "period")
            / _safe_segment(run_id, "run_id")
        )
        inputs = run_dir / "inputs"
        return RunPaths(
            run_dir=run_dir,
            inputs=inputs,
            snapshots=inputs / "snapshots",
            source=inputs / "source",
            effective=inputs / "effective",
            intermediate=run_dir / "intermediate",
            outputs=run_dir / "outputs",
            logs=run_dir / "logs",
            validation=run_dir / "validation",
            internal=run_dir / "internal",
            state=run_dir / "run_state.json",
            lock=run_dir / ".running.lock",
            manifest=run_dir / "run_manifest.json",
            manifest_sha256=run_dir / "run_manifest.sha256",
        )

    def create(self, contract_id: str, period: str, run_id: str) -> RunPaths:
        """Crea de forma exclusiva una carpeta de corrida nueva."""

        paths = self.paths(contract_id, period, run_id)
        paths.run_dir.mkdir(parents=True, exist_ok=False)
        for directory in (
            paths.snapshots,
            paths.source,
            paths.effective,
            paths.intermediate,
            paths.outputs,
            paths.logs,
            paths.validation,
            paths.internal,
        ):
            directory.mkdir(parents=True, exist_ok=False)
        self._write_text_atomic(paths.lock, f"run_id={run_id}\n")
        return paths

    def write_state(self, paths: RunPaths, payload: dict[str, Any]) -> None:
        if paths.manifest.exists():
            raise ExecutionError("Una corrida sellada no admite cambios.")
        write_json_atomic(paths.state, payload)

    def fail_unsealed(self, paths: RunPaths, payload: dict[str, Any]) -> None:
        """Cierra el lock y conserva evidencia de un fallo anterior al sellado."""

        if paths.manifest.exists():
            raise ExecutionError("Una corrida sellada no admite estado auxiliar.")
        write_json_atomic(paths.state, payload)
        paths.lock.unlink(missing_ok=True)

    def seal(self, paths: RunPaths, manifest: RunManifest) -> str:
        """Publica el manifest y su sidecar SHA-256 una única vez."""

        if paths.manifest.exists() or paths.manifest_sha256.exists():
            raise ExecutionError(f"La corrida ya está sellada: {paths.run_dir}")
        write_json_atomic(paths.manifest, manifest.model_dump(mode="json"))
        digest = sha256_file(paths.manifest)
        self._write_text_atomic(paths.manifest_sha256, f"{digest}  run_manifest.json\n")
        paths.state.unlink(missing_ok=True)
        paths.lock.unlink(missing_ok=True)
        return digest

    def load_manifest(self, run_dir: Path) -> RunManifest:
        path = run_dir.resolve() / "run_manifest.json"
        if not path.is_file():
            raise FileNotFoundError(f"No existe run_manifest.json en {run_dir.resolve()}.")
        try:
            return RunManifest.model_validate_json(path.read_bytes())
        except ValueError as exc:
            raise DataContractError(f"Manifest inválido en {path}: {exc}") from exc

    def resolve_run(self, contract_id: str, period: str, run_id: str) -> Path:
        path = self.paths(contract_id, period, run_id).run_dir
        if not path.is_dir():
            raise FileNotFoundError(f"No existe la corrida: {path}")
        return path

    def list_runs(self, contract_id: str, period: str) -> tuple[Path, ...]:
        root = (
            self.runs_root
            / _safe_segment(contract_id, "contract_id")
            / _safe_segment(period, "period")
        )
        if not root.is_dir():
            return ()
        return tuple(
            sorted(
                (
                    path
                    for path in root.iterdir()
                    if path.is_dir() and not path.name.startswith(".")
                ),
                reverse=True,
            )
        )

    def latest_run(self, contract_id: str, period: str) -> Path | None:
        runs = self.list_runs(contract_id, period)
        return runs[0] if runs else None

    def records_for_tree(
        self,
        run_dir: Path,
        tree: Path,
        role: FileRole,
    ) -> tuple[RunFileRecord, ...]:
        root = run_dir.resolve()
        records: list[RunFileRecord] = []
        if not tree.is_dir():
            return ()
        ignored = {
            "run_manifest.json",
            "run_manifest.sha256",
            "run_state.json",
            ".running.lock",
        }
        for path in sorted(item for item in tree.rglob("*") if item.is_file()):
            if path.name in ignored:
                continue
            if path.is_symlink():
                raise DataContractError(f"No se admiten symlinks en una corrida: {path}.")
            fingerprint = fingerprint_file(path, relative_to=root)
            records.append(
                RunFileRecord(
                    role=role,
                    logical_path=fingerprint.path,
                    stored_path=fingerprint.path,
                    size_bytes=fingerprint.size_bytes,
                    sha256=fingerprint.sha256,
                )
            )
        return tuple(records)

    def verify_run(self, run_dir: Path) -> VerificationReport:
        """Verifica manifest, sidecar, tamaños, hashes y archivos inesperados."""

        resolved = run_dir.resolve()
        missing: list[str] = []
        mismatched: list[str] = []
        unsafe: list[str] = []
        unexpected: list[str] = []
        warnings: list[str] = []
        errors: list[str] = []
        checked = 0
        checked_bytes = 0
        reference_checked = 0
        manifest_digest: str | None = None
        expected_stored: set[str] = set()
        try:
            manifest = self.load_manifest(resolved)
            if not manifest.sealed:
                errors.append("El manifest no declara sealed=true.")
            manifest_path = resolved / "run_manifest.json"
            manifest_digest = sha256_file(manifest_path)
            sidecar = resolved / "run_manifest.sha256"
            if not sidecar.is_file():
                missing.append("run_manifest.sha256")
            else:
                tokens = sidecar.read_text(encoding="utf-8").split()
                if not tokens or tokens[0] != manifest_digest:
                    mismatched.append("run_manifest.json")
            for record in manifest.files:
                if record.stored_path is not None:
                    expected_stored.add(record.stored_path)
                    stored_relative = PurePosixPath(record.stored_path)
                    if stored_relative.is_absolute() or ".." in stored_relative.parts:
                        unsafe.append(record.stored_path)
                        continue
                    path = resolved.joinpath(*stored_relative.parts)
                    if path.is_symlink() or not path.resolve().is_relative_to(resolved):
                        unsafe.append(record.stored_path)
                        continue
                elif record.source_path is not None:
                    if record.snapshot_mode != SnapshotMode.REFERENCE:
                        errors.append(
                            f"Archivo sin stored_path ni snapshot reference: {record.logical_path}."
                        )
                        continue
                    path = Path(record.source_path).resolve()
                    reference_checked += 1
                    warnings.append(
                        "Se verificó una referencia externa no autocontenida: "
                        f"{record.logical_path}."
                    )
                else:
                    errors.append(f"Archivo no verificable: {record.logical_path}.")
                    continue
                if not path.is_file():
                    missing.append(record.stored_path or record.source_path or record.logical_path)
                    continue
                checked += 1
                checked_bytes += path.stat().st_size
                if path.stat().st_size != record.size_bytes or sha256_file(path) != record.sha256:
                    mismatched.append(
                        record.stored_path or record.source_path or record.logical_path
                    )

            for path in sorted(item for item in resolved.rglob("*") if item.is_file()):
                relative = path.relative_to(resolved).as_posix()
                if path.is_symlink() or not path.resolve().is_relative_to(resolved):
                    unsafe.append(relative)
                    continue
                if relative.startswith("internal/") or path.name in _METADATA_FILES:
                    continue
                if relative not in expected_stored:
                    unexpected.append(relative)
        except (OSError, ValueError, DataContractError) as exc:
            errors.append(str(exc))
        passed = not (missing or mismatched or unsafe or unexpected or errors)
        return VerificationReport(
            target=resolved.as_posix(),
            status="PASS" if passed else "FAIL",
            manifest_sha256=manifest_digest,
            checked_files=checked,
            checked_bytes=checked_bytes,
            reference_files_checked=reference_checked,
            missing_files=tuple(sorted(set(missing))),
            mismatched_files=tuple(sorted(set(mismatched))),
            unsafe_paths=tuple(sorted(set(unsafe))),
            unexpected_files=tuple(sorted(set(unexpected))),
            warnings=tuple(sorted(set(warnings))),
            errors=tuple(errors),
        )

    def verify_zip(
        self,
        package_path: Path,
        *,
        limits: ZipVerificationLimits | None = None,
    ) -> VerificationReport:
        """Verifica un ZIP autocontenido mediante lectura streaming y límites seguros."""

        package = package_path.resolve()
        active_limits = limits or ZipVerificationLimits()
        missing: list[str] = []
        mismatched: list[str] = []
        unsafe: list[str] = []
        unexpected: list[str] = []
        errors: list[str] = []
        checked = 0
        checked_bytes = 0
        manifest_digest: str | None = None
        total_uncompressed = 0
        try:
            with zipfile.ZipFile(package) as archive:
                infos = archive.infolist()
                names = [info.filename for info in infos]
                if len(infos) > active_limits.max_files:
                    raise DataContractError(f"El ZIP excede {active_limits.max_files:,} miembros.")
                if len(names) != len(set(names)):
                    raise DataContractError("El ZIP contiene nombres de miembro duplicados.")
                file_infos: dict[str, zipfile.ZipInfo] = {}
                for info in infos:
                    if not _safe_member(info.filename):
                        unsafe.append(info.filename)
                        continue
                    if _is_zip_symlink(info):
                        unsafe.append(info.filename)
                        continue
                    if info.flag_bits & 0x1:
                        errors.append(f"Miembro cifrado no admitido: {info.filename}.")
                        continue
                    if info.is_dir():
                        continue
                    if info.file_size > active_limits.max_member_bytes:
                        errors.append(f"Miembro demasiado grande: {info.filename}.")
                    total_uncompressed += info.file_size
                    if total_uncompressed > active_limits.max_uncompressed_bytes:
                        raise DataContractError(
                            "El tamaño descomprimido del ZIP excede el límite permitido."
                        )
                    if (
                        info.file_size >= 10 * 1024**2
                        and info.compress_size > 0
                        and info.file_size / info.compress_size
                        > active_limits.max_compression_ratio
                    ):
                        errors.append(f"Ratio de compresión sospechoso: {info.filename}.")
                    file_infos[info.filename] = info

                manifests = [
                    name for name in file_infos if PurePosixPath(name).name == "run_manifest.json"
                ]
                if len(manifests) != 1:
                    raise DataContractError(
                        "El ZIP debe contener exactamente un run_manifest.json."
                    )
                manifest_name = manifests[0]
                manifest_info = file_infos[manifest_name]
                if manifest_info.file_size > active_limits.max_manifest_bytes:
                    raise DataContractError("run_manifest.json excede el tamaño máximo.")
                with archive.open(manifest_info) as manifest_file:
                    manifest_bytes = manifest_file.read(active_limits.max_manifest_bytes + 1)
                if len(manifest_bytes) > active_limits.max_manifest_bytes:
                    raise DataContractError("run_manifest.json excede el tamaño máximo.")
                manifest_digest = hashlib.sha256(manifest_bytes).hexdigest()
                manifest = RunManifest.model_validate_json(manifest_bytes)
                prefix = PurePosixPath(manifest_name).parent
                sidecar_name = (prefix / "run_manifest.sha256").as_posix()
                if sidecar_name not in file_infos:
                    missing.append("run_manifest.sha256")
                else:
                    with archive.open(file_infos[sidecar_name]) as sidecar_file:
                        sidecar_tokens = sidecar_file.read(4096).decode("utf-8").split()
                    if not sidecar_tokens or sidecar_tokens[0] != manifest_digest:
                        mismatched.append("run_manifest.json")

                expected_members = {manifest_name, sidecar_name}
                publication_member = (prefix / "publication_manifest.json").as_posix()
                if publication_member in file_infos:
                    expected_members.add(publication_member)
                for record in manifest.files:
                    if record.stored_path is None:
                        errors.append(
                            "El ZIP no es autocontenido porque el manifest contiene "
                            f"una referencia externa: {record.logical_path}."
                        )
                        continue
                    member = (prefix / record.stored_path).as_posix()
                    expected_members.add(member)
                    if not _safe_member(member):
                        unsafe.append(member)
                    elif member not in file_infos:
                        missing.append(record.stored_path)
                    else:
                        info = file_infos[member]
                        if info.file_size != record.size_bytes:
                            mismatched.append(record.stored_path)
                            continue
                        with archive.open(info) as member_file:
                            digest, size = _stream_sha256(member_file)
                        checked += 1
                        checked_bytes += size
                        if size != record.size_bytes or digest != record.sha256:
                            mismatched.append(record.stored_path)
                unexpected.extend(
                    name
                    for name in file_infos
                    if name not in expected_members
                    and not name.startswith((prefix / "internal").as_posix() + "/")
                )
        except (
            OSError,
            ValueError,
            zipfile.BadZipFile,
            KeyError,
            UnicodeDecodeError,
            DataContractError,
        ) as exc:
            errors.append(str(exc))
        passed = not (missing or mismatched or unsafe or unexpected or errors)
        return VerificationReport(
            target=package.as_posix(),
            status="PASS" if passed else "FAIL",
            manifest_sha256=manifest_digest,
            checked_files=checked,
            checked_bytes=checked_bytes,
            package_uncompressed_bytes=total_uncompressed,
            missing_files=tuple(sorted(set(missing))),
            mismatched_files=tuple(sorted(set(mismatched))),
            unsafe_paths=tuple(sorted(set(unsafe))),
            unexpected_files=tuple(sorted(set(unexpected))),
            errors=tuple(errors),
        )

    def publish(
        self,
        run_dir: Path,
        record: PublicationRecord,
        *,
        eligibility: PublicationEligibilityDecision | None = None,
    ) -> Path:
        """Crea una publicación inmutable sin modificar la corrida original."""

        source_run = run_dir.resolve()
        destination = (
            self.publication_root
            / _safe_segment(record.contract_id, "contract_id")
            / _safe_segment(record.period, "period")
            / _safe_segment(record.run_id, "run_id")
        )
        if destination.exists():
            raise ExecutionError(f"La publicación ya existe: {destination}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        staging_root = self.publication_root / "_staging"
        staging_root.mkdir(parents=True, exist_ok=True)
        temporary = Path(tempfile.mkdtemp(prefix=".p.", dir=staging_root))
        try:
            for name in ("inputs", "intermediate", "outputs", "logs", "validation"):
                source = source_run / name
                if source.is_dir():
                    self._hardlink_tree(source, temporary / name)
            shutil.copyfile(source_run / "run_manifest.json", temporary / "run_manifest.json")
            shutil.copyfile(
                source_run / "run_manifest.sha256",
                temporary / "run_manifest.sha256",
            )
            write_json_atomic(
                temporary / "publication_manifest.json",
                record.model_dump(mode="json"),
            )
            if eligibility is not None:
                write_json_atomic(
                    temporary / "publication_eligibility.json",
                    eligibility.model_dump(mode="json"),
                )
            os.replace(temporary, destination)
            current_payload: dict[str, object] = {
                "schema_version": "1.0.0",
                "status": "PUBLISHED",
                "contract_id": record.contract_id,
                "period": record.period,
                "run_id": record.run_id,
                "publication_id": record.publication_id,
                "publication_path": destination.as_posix(),
                "published_at_utc": record.published_at_utc,
            }
            if eligibility is not None:
                current_payload["eligibility_decision_id"] = eligibility.decision_id
            write_json_atomic(destination.parent / "current.json", current_payload)
            return destination
        except BaseException:
            shutil.rmtree(temporary, ignore_errors=True)
            raise

    @staticmethod
    def _write_text_atomic(path: Path, payload: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{path.name}.",
            suffix=".tmp",
            dir=path.parent,
        )
        temporary = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as file:
                file.write(payload)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, path)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise

    @staticmethod
    def _hardlink_tree(source: Path, destination: Path) -> None:
        for path in sorted(item for item in source.rglob("*") if item.is_file()):
            if path.is_symlink():
                raise DataContractError(f"No se publican symlinks: {path}.")
            target = destination / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(path, target)
            except OSError:
                shutil.copyfile(path, target)


__all__ = ["RunPaths", "RunRepository", "ZipVerificationLimits"]
