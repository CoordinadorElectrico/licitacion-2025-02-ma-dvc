"""Caché por hashes para planificación y reanudación mensual."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..domain.workflow import StageDefinition, WorkflowStage
from .config import write_json_atomic
from .hashing import sha256_file, sha256_text


@dataclass(frozen=True, slots=True)
class CachedFileHash:
    """Hash reutilizable mientras tamaño y mtime permanezcan estables."""

    size_bytes: int
    modified_ns: int
    sha256: str

    def to_dict(self) -> dict[str, int | str]:
        return {
            "size_bytes": self.size_bytes,
            "modified_ns": self.modified_ns,
            "sha256": self.sha256,
        }


class FileHashIndex:
    """Índice persistente para evitar rehashear archivos operativos grandes."""

    def __init__(self, path: Path) -> None:
        self.path = path.resolve()
        self._entries = self._load()
        self._dirty = False

    def _load(self) -> dict[str, CachedFileHash]:
        if not self.path.is_file():
            return {}
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        entries: dict[str, CachedFileHash] = {}
        raw_entries = payload.get("files") if isinstance(payload, dict) else None
        if not isinstance(raw_entries, dict):
            return entries
        for key, value in raw_entries.items():
            if not isinstance(value, dict):
                continue
            try:
                entries[str(key)] = CachedFileHash(
                    size_bytes=int(value["size_bytes"]),
                    modified_ns=int(value["modified_ns"]),
                    sha256=str(value["sha256"]),
                )
            except (KeyError, TypeError, ValueError):
                continue
        return entries

    def digest(self, path: Path) -> str:
        resolved = path.resolve()
        stat = resolved.stat()
        key = resolved.as_posix()
        cached = self._entries.get(key)
        if (
            cached is not None
            and cached.size_bytes == stat.st_size
            and cached.modified_ns == stat.st_mtime_ns
        ):
            return cached.sha256
        digest = sha256_file(resolved)
        self._entries[key] = CachedFileHash(
            size_bytes=stat.st_size,
            modified_ns=stat.st_mtime_ns,
            sha256=digest,
        )
        self._dirty = True
        return digest

    def save(self) -> None:
        if not self._dirty:
            return
        write_json_atomic(
            self.path,
            {
                "schema_version": "1.0.0",
                "files": {key: value.to_dict() for key, value in sorted(self._entries.items())},
            },
        )
        self._dirty = False


@dataclass(frozen=True, slots=True)
class StageCacheRecord:
    """Estado verificable de una etapa ejecutada previamente."""

    stage: WorkflowStage
    signature: str
    outputs: dict[str, str]
    completed_at_utc: str

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": "1.0.0",
            "stage": self.stage.value,
            "signature": self.signature,
            "outputs": self.outputs,
            "completed_at_utc": self.completed_at_utc,
        }


class WorkflowCache:
    """Persistencia de firmas de etapas por contrato y período."""

    def __init__(
        self,
        repo_root: Path,
        contract_id: str,
        period: str,
        *,
        base_dir: Path | None = None,
    ) -> None:
        self.repo_root = repo_root.resolve()
        base = (base_dir or self.repo_root / ".ma-dvc").resolve()
        self.hash_index = FileHashIndex(base / "hash-index.json")
        self.stage_dir = base / "cache" / contract_id / period

    def _display(self, path: Path) -> str:
        resolved = path.resolve()
        try:
            return resolved.relative_to(self.repo_root).as_posix()
        except ValueError:
            return resolved.as_posix()

    def stage_path(self, stage: WorkflowStage) -> Path:
        return self.stage_dir / f"{stage.value}.json"

    def compute_signature(self, definition: StageDefinition) -> str | None:
        if any(not path.is_file() for path in definition.signature_inputs):
            return None
        files = [
            {
                "path": self._display(path),
                "sha256": self.hash_index.digest(path),
            }
            for path in sorted(
                definition.signature_inputs,
                key=lambda item: item.as_posix(),
            )
        ]
        payload = json.dumps(
            {
                "stage": definition.stage.value,
                "commands": [command.to_dict() for command in definition.commands],
                "inputs": files,
                "outputs": [self._display(path) for path in definition.outputs],
                "internal_action": (
                    definition.internal_action.value
                    if definition.internal_action is not None
                    else None
                ),
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        self.hash_index.save()
        return sha256_text(payload)

    def load(self, stage: WorkflowStage) -> StageCacheRecord | None:
        path = self.stage_path(stage)
        if not path.is_file():
            return None
        try:
            payload: Any = json.loads(path.read_text(encoding="utf-8"))
            outputs = payload.get("outputs")
            if not isinstance(outputs, dict):
                return None
            return StageCacheRecord(
                stage=WorkflowStage(str(payload["stage"])),
                signature=str(payload["signature"]),
                outputs={str(key): str(value) for key, value in outputs.items()},
                completed_at_utc=str(payload["completed_at_utc"]),
            )
        except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError):
            return None

    def validate(
        self,
        definition: StageDefinition,
        signature: str | None,
    ) -> bool:
        if signature is None or not definition.outputs:
            return False
        record = self.load(definition.stage)
        if record is None or record.signature != signature:
            return False
        for output in definition.outputs:
            if not output.is_file():
                return False
            expected = record.outputs.get(self._display(output))
            if expected is None or self.hash_index.digest(output) != expected:
                return False
        self.hash_index.save()
        return True

    def write(
        self,
        definition: StageDefinition,
        signature: str,
        *,
        completed_at_utc: str,
    ) -> None:
        outputs = {
            self._display(path): self.hash_index.digest(path)
            for path in definition.outputs
            if path.is_file()
        }
        self.hash_index.save()
        write_json_atomic(
            self.stage_path(definition.stage),
            StageCacheRecord(
                stage=definition.stage,
                signature=signature,
                outputs=outputs,
                completed_at_utc=completed_at_utc,
            ).to_dict(),
        )


__all__ = [
    "CachedFileHash",
    "FileHashIndex",
    "StageCacheRecord",
    "WorkflowCache",
]
