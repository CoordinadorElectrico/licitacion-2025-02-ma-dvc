"""Almacén SHA-256 para inmovilizar insumos sin duplicarlos por corrida."""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..domain.errors import DataContractError
from .hashing import sha256_file


@dataclass(frozen=True, slots=True)
class StoredObject:
    """Objeto verificado dentro del almacén por contenido."""

    path: Path
    sha256: str
    size_bytes: int
    created: bool


class ContentAddressedStore:
    """Persistencia deduplicada por SHA-256 con publicación atómica."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def object_path(self, digest: str) -> Path:
        if len(digest) != 64 or any(character not in "0123456789abcdef" for character in digest):
            raise ValueError(f"SHA-256 inválido: {digest!r}.")
        return self.root / digest[:2] / digest[2:4] / digest

    def ingest(self, source: Path) -> StoredObject:
        """Copia una vez el contenido y verifica que no haya cambiado durante la copia."""

        resolved = source.resolve()
        if not resolved.is_file():
            raise FileNotFoundError(f"No existe insumo para inmovilizar: {resolved}")

        digest = sha256_file(resolved)
        destination = self.object_path(digest)
        size_bytes = resolved.stat().st_size
        if destination.is_file():
            self._verify_existing(destination, digest, size_bytes)
            self._make_read_only(destination)
            return StoredObject(destination, digest, size_bytes, False)

        destination.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{digest}.",
            suffix=".tmp",
            dir=destination.parent,
        )
        os.close(descriptor)
        temporary = Path(temporary_name)
        try:
            shutil.copyfile(resolved, temporary)
            if temporary.stat().st_size != size_bytes or sha256_file(temporary) != digest:
                raise DataContractError(f"El insumo cambió durante el snapshot: {resolved}.")
            try:
                os.replace(temporary, destination)
                self._make_read_only(destination)
                created = True
            except FileExistsError:
                temporary.unlink(missing_ok=True)
                self._verify_existing(destination, digest, size_bytes)
                self._make_read_only(destination)
                created = False
            return StoredObject(destination, digest, size_bytes, created)
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise

    def materialize(self, stored: StoredObject, destination: Path) -> str:
        """Materializa un objeto mediante hardlink o copia verificada."""

        target = destination.resolve()
        if target.exists():
            raise FileExistsError(f"La ruta inmutable ya existe: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(stored.path, target)
            method = "hardlink"
        except OSError:
            shutil.copyfile(stored.path, target)
            method = "copy"
        self._make_read_only(target)
        if target.stat().st_size != stored.size_bytes or sha256_file(target) != stored.sha256:
            target.unlink(missing_ok=True)
            raise DataContractError(f"Falló la materialización verificada: {target}")
        return method

    @staticmethod
    def _make_read_only(path: Path) -> None:
        """Reduce el riesgo de modificar un objeto compartido por hardlink."""

        try:
            path.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        except OSError as exc:
            raise DataContractError(
                f"No fue posible proteger el objeto inmutable: {path}."
            ) from exc

    @staticmethod
    def _verify_existing(path: Path, digest: str, size_bytes: int) -> None:
        if path.stat().st_size != size_bytes or sha256_file(path) != digest:
            raise DataContractError(f"Objeto inconsistente en content store: {path}.")


__all__ = ["ContentAddressedStore", "StoredObject"]
