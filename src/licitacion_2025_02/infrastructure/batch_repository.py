"""Persistencia atómica de batches y aliases operacionales sin symlinks."""

from __future__ import annotations

import re
from pathlib import Path

from ..domain.batches import BatchManifest, RunAliasIndex
from ..domain.errors import DataContractError, ExecutionError
from .config import write_json_atomic

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _safe_segment(value: str, name: str) -> str:
    normalized = value.strip()
    if not _SAFE_SEGMENT.fullmatch(normalized) or normalized in {".", ".."}:
        raise ValueError(f"{name} inseguro: {value!r}.")
    return normalized


class BatchRepository:
    """Guarda manifests de rango con control optimista de revisión."""

    def __init__(self, runs_root: Path) -> None:
        self.runs_root = runs_root.expanduser().resolve()
        self.root = self.runs_root / "_batches"

    def batch_dir(self, contract_id: str, batch_id: str) -> Path:
        return (
            self.root
            / _safe_segment(contract_id, "contract_id")
            / _safe_segment(batch_id, "batch_id")
        )

    def manifest_path(self, contract_id: str, batch_id: str) -> Path:
        return self.batch_dir(contract_id, batch_id) / "batch_manifest.json"

    def create(self, manifest: BatchManifest) -> Path:
        destination = self.manifest_path(manifest.contract_id, manifest.batch_id)
        if destination.exists():
            raise ExecutionError(f"El batch ya existe: {destination.parent}.")
        destination.parent.mkdir(parents=True, exist_ok=False)
        write_json_atomic(destination, manifest.model_dump(mode="json"))
        return destination

    def load(self, contract_id: str, batch_id: str) -> BatchManifest:
        path = self.manifest_path(contract_id, batch_id)
        if not path.is_file():
            raise FileNotFoundError(f"No existe el batch: {path.parent}.")
        try:
            return BatchManifest.model_validate_json(path.read_bytes())
        except ValueError as exc:
            raise DataContractError(f"Manifest de batch inválido en {path}: {exc}") from exc

    def save(self, manifest: BatchManifest, *, expected_revision: int) -> Path:
        destination = self.manifest_path(manifest.contract_id, manifest.batch_id)
        current = self.load(manifest.contract_id, manifest.batch_id)
        if current.sealed:
            if current == manifest:
                return destination
            raise ExecutionError(f"El batch sellado no admite cambios: {destination.parent}.")
        if current.revision != expected_revision:
            raise ExecutionError(
                "El batch cambió durante la operación: "
                f"esperado={expected_revision}, observado={current.revision}."
            )
        if manifest.revision != expected_revision + 1:
            raise ValueError("La nueva revisión debe incrementar exactamente en uno.")
        write_json_atomic(destination, manifest.model_dump(mode="json"))
        return destination

    def list(self, contract_id: str) -> tuple[Path, ...]:
        root = self.root / _safe_segment(contract_id, "contract_id")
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

    def latest_for_range(
        self,
        contract_id: str,
        start_period: str,
        end_period: str,
        *,
        resumable_only: bool = False,
    ) -> BatchManifest | None:
        for directory in self.list(contract_id):
            try:
                manifest = self.load(contract_id, directory.name)
            except (OSError, ValueError):
                continue
            if manifest.start_period != start_period or manifest.end_period != end_period:
                continue
            if resumable_only and manifest.sealed:
                continue
            return manifest
        return None


class RunAliasRepository:
    """Almacena aliases JSON portables por contrato y período."""

    def __init__(self, runs_root: Path) -> None:
        self.runs_root = runs_root.expanduser().resolve()
        self.root = self.runs_root / "_indexes"

    def path(self, contract_id: str, period: str) -> Path:
        return (
            self.root
            / _safe_segment(contract_id, "contract_id")
            / _safe_segment(period, "period")
            / "aliases.json"
        )

    def load(self, contract_id: str, period: str) -> RunAliasIndex | None:
        path = self.path(contract_id, period)
        if not path.is_file():
            return None
        try:
            return RunAliasIndex.model_validate_json(path.read_bytes())
        except ValueError as exc:
            raise DataContractError(f"Índice de aliases inválido en {path}: {exc}") from exc

    def write(self, index: RunAliasIndex) -> Path:
        destination = self.path(index.contract_id, index.period)
        write_json_atomic(destination, index.model_dump(mode="json"))
        return destination


__all__ = ["BatchRepository", "RunAliasRepository"]
