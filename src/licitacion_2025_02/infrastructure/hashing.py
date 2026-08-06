"""Funciones determinísticas de hashing para artefactos y manifests."""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class FileFingerprint:
    """Huella reproducible de un archivo."""

    path: str
    size_bytes: int
    sha256: str

    def to_dict(self) -> dict[str, str | int]:
        return asdict(self)


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_text(text: str, *, encoding: str = "utf-8") -> str:
    return sha256_bytes(text.encode(encoding))


def sha256_file(path: Path, *, chunk_size: int = 1024 * 1024) -> str:
    """Calcula SHA-256 sin cargar el archivo completo en memoria."""

    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def fingerprint_file(path: Path, *, relative_to: Path | None = None) -> FileFingerprint:
    """Construye una huella con ruta portable, tamaño y SHA-256."""

    resolved = path.resolve()
    display_path = (
        resolved.relative_to(relative_to.resolve()).as_posix()
        if relative_to is not None
        else resolved.as_posix()
    )
    return FileFingerprint(
        path=display_path,
        size_bytes=resolved.stat().st_size,
        sha256=sha256_file(resolved),
    )


__all__ = [
    "FileFingerprint",
    "fingerprint_file",
    "sha256_bytes",
    "sha256_file",
    "sha256_text",
]
