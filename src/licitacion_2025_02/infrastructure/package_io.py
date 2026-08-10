"""Escritura determinística y verificación segura del paquete oficial."""

from __future__ import annotations

import codecs
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Protocol

from ..domain.packages import OfficialPackageManifest
from ..domain.runs import VerificationReport
from .hashing import sha256_file
from .run_repository import ZipVerificationLimits

_CHUNK_BYTES = 4 * 1024 * 1024
_FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
_WINDOWS_ABSOLUTE = re.compile(r"(?i)(?:^|[\s\"'=])(?:[a-z]:[\\/])")
_PERSONAL_PATH = re.compile(
    r"(?i)(?:[a-z]:[\\/](?:users|documents and settings)[\\/]|/home/|/users/)"
)
_TEXT_SUFFIXES = {
    ".csv",
    ".json",
    ".md",
    ".txt",
    ".toml",
    ".yaml",
    ".yml",
    ".xml",
    ".spdx",
}
_CORE_CREATED = re.compile(rb"(<dcterms:created\b[^>]*>)([^<]+)(</dcterms:created>)")
_CORE_MODIFIED = re.compile(rb"(<dcterms:modified\b[^>]*>)([^<]+)(</dcterms:modified>)")


def _safe_member(name: str) -> bool:
    member = PurePosixPath(name)
    return (
        not member.is_absolute()
        and bool(member.parts)
        and ".." not in member.parts
        and "\\" not in name
    )


def _is_symlink(info: zipfile.ZipInfo) -> bool:
    mode = (info.external_attr >> 16) & 0o170000
    return mode == stat.S_IFLNK


class _BinaryReadable(Protocol):
    """Interfaz mínima para streams binarios de archivos y miembros ZIP."""

    def read(self, size: int = -1) -> bytes: ...


def _stream_sha256(stream: _BinaryReadable) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    while chunk := stream.read(_CHUNK_BYTES):
        digest.update(chunk)
        size += len(chunk)
    return digest.hexdigest(), size


def _text_contains_local_path(text: str) -> bool:
    return bool(_PERSONAL_PATH.search(text) or _WINDOWS_ABSOLUTE.search(text))


def _stream_contains_local_path(stream: _BinaryReadable) -> bool:
    decoder = codecs.getincrementaldecoder("utf-8")()
    tail = ""
    while chunk := stream.read(_CHUNK_BYTES):
        text = tail + decoder.decode(chunk)
        if _text_contains_local_path(text):
            return True
        tail = text[-256:]
    return _text_contains_local_path(tail + decoder.decode(b"", final=True))


def _scan_zip_text_member(archive: zipfile.ZipFile, info: zipfile.ZipInfo) -> bool:
    suffix = PurePosixPath(info.filename).suffix.casefold()
    if suffix not in _TEXT_SUFFIXES:
        return False
    with archive.open(info) as stream:
        return _stream_contains_local_path(stream)


def combined_content_hash(records: Iterable[tuple[str, str, int]]) -> str:
    """Calcula una huella estable del conjunto path/hash/tamaño."""

    digest = hashlib.sha256()
    for path, file_hash, size in sorted(records):
        digest.update(path.encode("utf-8"))
        digest.update(b"\0")
        digest.update(file_hash.encode("ascii"))
        digest.update(b"\0")
        digest.update(str(size).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def write_checksums(root: Path, relative_paths: Iterable[str], destination: Path) -> None:
    """Escribe CHECKSUMS.sha256 con rutas POSIX ordenadas."""

    lines = []
    for relative in sorted(set(relative_paths)):
        path = root / Path(*PurePosixPath(relative).parts)
        lines.append(f"{sha256_file(path)}  {relative}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def deterministic_zip(source_dir: Path, destination: Path) -> None:
    """Crea un ZIP byte-estable con orden, permisos y timestamps normalizados."""

    source = source_dir.resolve()
    target = destination.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
    )
    os.close(fd)
    temporary = Path(temporary_name)
    try:
        with zipfile.ZipFile(
            temporary,
            "w",
            compression=zipfile.ZIP_DEFLATED,
            compresslevel=9,
            strict_timestamps=True,
        ) as archive:
            for path in sorted(item for item in source.rglob("*") if item.is_file()):
                relative = path.relative_to(source).as_posix()
                info = zipfile.ZipInfo(relative, date_time=_FIXED_ZIP_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                info.flag_bits |= 0x800
                archive.writestr(info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
        os.replace(temporary, target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def _canonical_member_payload(name: str, payload: bytes) -> bytes:
    """Normaliza metadata volátil interna de contenedores Office."""

    if name != "docProps/core.xml":
        return payload
    created = _CORE_CREATED.search(payload)
    if created is None:
        return payload
    created_value = created.group(2)
    return _CORE_MODIFIED.sub(
        lambda match: match.group(1) + created_value + match.group(3),
        payload,
        count=1,
    )


def canonicalize_zip_container(path: Path) -> None:
    """Normaliza timestamps/orden de un XLSX o wheel sin cambiar sus miembros."""

    source = path.resolve()
    temporary_dir = Path(tempfile.mkdtemp(prefix=f".{source.stem}.canon.", dir=source.parent))
    temporary_zip = temporary_dir / source.name
    try:
        with (
            zipfile.ZipFile(source) as archive,
            zipfile.ZipFile(
                temporary_zip,
                "w",
                compression=zipfile.ZIP_DEFLATED,
                compresslevel=9,
                strict_timestamps=True,
            ) as output,
        ):
            for member in sorted(archive.infolist(), key=lambda item: item.filename):
                if member.is_dir():
                    continue
                if not _safe_member(member.filename) or _is_symlink(member):
                    raise ValueError(f"Miembro inseguro en contenedor ZIP: {member.filename}.")
                info = zipfile.ZipInfo(member.filename, date_time=_FIXED_ZIP_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                info.flag_bits |= 0x800
                payload = _canonical_member_payload(member.filename, archive.read(member))
                output.writestr(info, payload, compress_type=zipfile.ZIP_DEFLATED)
        os.replace(temporary_zip, source)
    finally:
        shutil.rmtree(temporary_dir, ignore_errors=True)


def assert_external_safe(root: Path) -> None:
    """Rechaza nombres y textos que expongan rutas personales o material transitorio."""

    base = root.resolve()
    prohibited = {
        ".git",
        ".venv",
        "__pycache__",
        "legacy",
        "_benchmarks",
        "_runs",
        "respaldos",
        "backups",
    }
    violations: list[str] = []
    for path in sorted(item for item in base.rglob("*") if item.is_file()):
        relative = path.relative_to(base)
        folded_parts = {part.casefold() for part in relative.parts}
        if prohibited & folded_parts or (relative.parts and relative.parts[0].casefold() == "runs"):
            violations.append(f"segmento prohibido: {relative.as_posix()}")
            continue
        if path.suffix.casefold() not in _TEXT_SUFFIXES:
            continue
        try:
            with path.open("rb") as stream:
                contains_local_path = _stream_contains_local_path(stream)
        except UnicodeDecodeError:
            violations.append(f"texto no UTF-8: {relative.as_posix()}")
            continue
        if contains_local_path:
            violations.append(f"ruta local detectada: {relative.as_posix()}")
    if violations:
        raise ValueError("Paquete externo inseguro: " + "; ".join(violations[:20]))


def _load_checksums(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in text.splitlines():
        if not line.strip():
            continue
        digest, separator, path = line.partition("  ")
        if not separator or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"Línea CHECKSUMS inválida: {line!r}.")
        if not _safe_member(path) or path in result:
            raise ValueError(f"Ruta CHECKSUMS inválida o duplicada: {path!r}.")
        result[path] = digest
    return result


def verify_official_package(
    target: Path,
    *,
    limits: ZipVerificationLimits | None = None,
) -> VerificationReport:
    """Verifica un directorio o ZIP de paquete oficial sin extraerlo."""

    resolved = target.resolve()
    active_limits = limits or ZipVerificationLimits(
        max_files=50_000,
        max_uncompressed_bytes=50 * 1024**3,
        max_member_bytes=20 * 1024**3,
        max_manifest_bytes=16 * 1024**2,
        max_compression_ratio=2_000.0,
    )
    missing: list[str] = []
    mismatched: list[str] = []
    unsafe: list[str] = []
    unexpected: list[str] = []
    errors: list[str] = []
    checked = 0
    checked_bytes = 0
    manifest_digest: str | None = None
    total_uncompressed = 0
    actual_records: list[tuple[str, str, int]] = []

    try:
        if resolved.is_dir():
            manifest_path = resolved / "manifest" / "package_manifest.json"
            sidecar_path = resolved / "manifest" / "package_manifest.sha256"
            checksums_path = resolved / "manifest" / "CHECKSUMS.sha256"
            manifest_bytes = manifest_path.read_bytes()
            manifest_digest = hashlib.sha256(manifest_bytes).hexdigest()
            manifest = OfficialPackageManifest.model_validate_json(manifest_bytes)
            sidecar_tokens = sidecar_path.read_text(encoding="utf-8").split()
            if not sidecar_tokens or sidecar_tokens[0] != manifest_digest:
                mismatched.append("manifest/package_manifest.json")
            checksums = _load_checksums(checksums_path.read_text(encoding="utf-8"))
            expected_checksum_paths = {
                "manifest/package_manifest.json",
                *(record.path for record in manifest.files),
            }
            if set(checksums) != expected_checksum_paths:
                mismatched.append("manifest/CHECKSUMS.sha256")
            expected = {
                "manifest/package_manifest.json",
                "manifest/package_manifest.sha256",
                "manifest/CHECKSUMS.sha256",
                *(record.path for record in manifest.files),
            }
            actual = {
                path.relative_to(resolved).as_posix()
                for path in resolved.rglob("*")
                if path.is_file()
            }
            unexpected.extend(sorted(actual - expected))
            missing.extend(sorted(expected - actual))
            for record in manifest.files:
                path = resolved / Path(*PurePosixPath(record.path).parts)
                if not path.is_file():
                    continue
                digest = sha256_file(path)
                size = path.stat().st_size
                actual_records.append((record.path, digest, size))
                checked += 1
                checked_bytes += size
                if size != record.size_bytes or digest != record.sha256:
                    mismatched.append(record.path)
                if checksums.get(record.path) != digest:
                    mismatched.append(f"CHECKSUMS:{record.path}")
            if checksums.get("manifest/package_manifest.json") != manifest_digest:
                mismatched.append("CHECKSUMS:manifest/package_manifest.json")
            if (
                len(actual_records) == len(manifest.files)
                and combined_content_hash(actual_records) != manifest.package_content_set_sha256
            ):
                mismatched.append("package_content_set_sha256")
            assert_external_safe(resolved)
        elif resolved.is_file() and resolved.suffix.casefold() == ".zip":
            with zipfile.ZipFile(resolved) as archive:
                infos = archive.infolist()
                if len(infos) > active_limits.max_files:
                    raise ValueError("El paquete excede el máximo de miembros permitido.")
                names = [info.filename for info in infos]
                if len(names) != len(set(names)):
                    raise ValueError("El paquete contiene miembros duplicados.")
                files: dict[str, zipfile.ZipInfo] = {}
                for info in infos:
                    if not _safe_member(info.filename) or _is_symlink(info):
                        unsafe.append(info.filename)
                        continue
                    if info.is_dir():
                        continue
                    if info.flag_bits & 0x1:
                        errors.append(f"Miembro cifrado no admitido: {info.filename}.")
                    if info.file_size > active_limits.max_member_bytes:
                        errors.append(f"Miembro demasiado grande: {info.filename}.")
                    total_uncompressed += info.file_size
                    if total_uncompressed > active_limits.max_uncompressed_bytes:
                        raise ValueError("El tamaño descomprimido excede el límite permitido.")
                    if (
                        info.file_size >= 10 * 1024**2
                        and info.compress_size > 0
                        and info.file_size / info.compress_size
                        > active_limits.max_compression_ratio
                    ):
                        errors.append(f"Ratio de compresión sospechoso: {info.filename}.")
                    files[info.filename] = info
                manifest_name = "manifest/package_manifest.json"
                sidecar_name = "manifest/package_manifest.sha256"
                checksums_name = "manifest/CHECKSUMS.sha256"
                for required in (manifest_name, sidecar_name, checksums_name):
                    if required not in files:
                        missing.append(required)
                if missing:
                    raise ValueError("Faltan archivos estructurales del paquete.")
                if files[manifest_name].file_size > active_limits.max_manifest_bytes:
                    raise ValueError("package_manifest.json excede el tamaño máximo.")
                manifest_bytes = archive.read(manifest_name)
                manifest_digest = hashlib.sha256(manifest_bytes).hexdigest()
                manifest = OfficialPackageManifest.model_validate_json(manifest_bytes)
                sidecar_tokens = archive.read(sidecar_name).decode("utf-8").split()
                if not sidecar_tokens or sidecar_tokens[0] != manifest_digest:
                    mismatched.append(manifest_name)
                checksums = _load_checksums(archive.read(checksums_name).decode("utf-8"))
                expected_checksum_paths = {
                    manifest_name,
                    *(record.path for record in manifest.files),
                }
                if set(checksums) != expected_checksum_paths:
                    mismatched.append(checksums_name)
                expected = {
                    manifest_name,
                    sidecar_name,
                    checksums_name,
                    *(record.path for record in manifest.files),
                }
                unexpected.extend(sorted(set(files) - expected))
                missing.extend(sorted(expected - set(files)))
                for record in manifest.files:
                    member_info = files.get(record.path)
                    if member_info is None:
                        continue
                    with archive.open(member_info) as stream:
                        digest, size = _stream_sha256(stream)
                    actual_records.append((record.path, digest, size))
                    checked += 1
                    checked_bytes += size
                    if size != record.size_bytes or digest != record.sha256:
                        mismatched.append(record.path)
                    if checksums.get(record.path) != digest:
                        mismatched.append(f"CHECKSUMS:{record.path}")
                    if _scan_zip_text_member(archive, member_info):
                        unsafe.append(f"ruta local detectada: {record.path}")
                if checksums.get(manifest_name) != manifest_digest:
                    mismatched.append(f"CHECKSUMS:{manifest_name}")
                if (
                    len(actual_records) == len(manifest.files)
                    and combined_content_hash(actual_records) != manifest.package_content_set_sha256
                ):
                    mismatched.append("package_content_set_sha256")
        else:
            raise ValueError("El objetivo no es un directorio ni ZIP de paquete oficial.")
    except (
        OSError,
        ValueError,
        KeyError,
        UnicodeDecodeError,
        json.JSONDecodeError,
        zipfile.BadZipFile,
    ) as exc:
        errors.append(str(exc))

    passed = not (missing or mismatched or unsafe or unexpected or errors)
    return VerificationReport(
        target=resolved.as_posix(),
        status="PASS" if passed else "FAIL",
        manifest_sha256=manifest_digest,
        checked_files=checked,
        checked_bytes=checked_bytes,
        package_uncompressed_bytes=(total_uncompressed or None),
        missing_files=tuple(sorted(set(missing))),
        mismatched_files=tuple(sorted(set(mismatched))),
        unsafe_paths=tuple(sorted(set(unsafe))),
        unexpected_files=tuple(sorted(set(unexpected))),
        errors=tuple(errors),
    )


__all__ = [
    "assert_external_safe",
    "canonicalize_zip_container",
    "combined_content_hash",
    "deterministic_zip",
    "verify_official_package",
    "write_checksums",
]
