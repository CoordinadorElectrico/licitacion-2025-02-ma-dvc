"""Repositorio append-only para registros desacoplados del lifecycle de corridas."""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

from pydantic import BaseModel

from ..domain.errors import DataContractError, ExecutionError
from ..domain.lifecycle import (
    EconomicValidationRecord,
    PackageRecord,
    PerformanceAssessmentRecord,
    PublicationEligibilityDecision,
    RunManifestV2,
)
from .config import write_json_atomic
from .hashing import sha256_file

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

_RECORD_MODELS: dict[str, type[BaseModel]] = {
    "economic_validations": EconomicValidationRecord,
    "performance_assessments": PerformanceAssessmentRecord,
    "publication_eligibility": PublicationEligibilityDecision,
    "packages": PackageRecord,
    "run_manifests_v2": RunManifestV2,
}

_RECORD_DIRECTORIES: dict[str, str] = {
    "economic_validations": "economic",
    "performance_assessments": "performance",
    "publication_eligibility": "eligibility",
    "packages": "packages",
    "run_manifests_v2": "manifests",
}


def _safe_segment(value: str, field_name: str) -> str:
    normalized = value.strip()
    if not _SAFE_SEGMENT.fullmatch(normalized) or normalized in {".", ".."}:
        raise ValueError(f"{field_name} inseguro: {value!r}.")
    return normalized


class LifecycleRepository:
    """Persiste registros JSON inmutables fuera de la corrida sellada."""

    def __init__(self, runs_root: Path) -> None:
        self.runs_root = runs_root.resolve()
        self.root = self.runs_root / "_lifecycle"

    def run_root(self, contract_id: str, period: str, run_id: str) -> Path:
        return (
            self.root
            / _safe_segment(contract_id, "contract_id")
            / _safe_segment(period, "period")
            / _safe_segment(run_id, "run_id")
        )

    def record_dir(
        self,
        contract_id: str,
        period: str,
        run_id: str,
        kind: str,
    ) -> Path:
        if kind not in _RECORD_MODELS:
            raise ValueError(f"Tipo de registro lifecycle no soportado: {kind!r}.")
        return self.run_root(contract_id, period, run_id) / _RECORD_DIRECTORIES[kind]

    def append[RecordT: BaseModel](
        self,
        *,
        contract_id: str,
        period: str,
        run_id: str,
        kind: str,
        record_id: str,
        record: RecordT,
    ) -> tuple[Path, str]:
        """Escribe una única vez y devuelve ruta y SHA-256."""

        expected_model = _RECORD_MODELS.get(kind)
        if expected_model is None:
            raise ValueError(f"Tipo de registro lifecycle no soportado: {kind!r}.")
        if not isinstance(record, expected_model):
            raise TypeError(
                f"Registro {kind!r} debe ser {expected_model.__name__}, no {type(record).__name__}."
            )
        destination = self.record_dir(contract_id, period, run_id, kind) / (
            f"{_safe_segment(record_id, 'record_id')}.json"
        )
        if destination.exists():
            raise ExecutionError(f"El registro lifecycle ya existe: {destination}.")
        write_json_atomic(destination, record.model_dump(mode="json"))
        return destination, sha256_file(destination)

    def load[RecordT: BaseModel](self, path: Path, model_type: type[RecordT]) -> RecordT:
        resolved = path.resolve()
        if not resolved.is_file() or not resolved.is_relative_to(self.root.resolve()):
            raise FileNotFoundError(f"No existe registro lifecycle seguro: {resolved}.")
        try:
            return model_type.model_validate_json(resolved.read_bytes())
        except ValueError as exc:
            raise DataContractError(f"Registro lifecycle inválido en {resolved}: {exc}") from exc

    def list_paths(
        self,
        *,
        contract_id: str,
        period: str,
        run_id: str,
        kind: str,
    ) -> tuple[Path, ...]:
        directory = self.record_dir(contract_id, period, run_id, kind)
        if not directory.is_dir():
            return ()
        return tuple(sorted(directory.glob("*.json")))

    def list_records[RecordT: BaseModel](
        self,
        *,
        contract_id: str,
        period: str,
        run_id: str,
        kind: str,
        model_type: type[RecordT],
    ) -> tuple[tuple[Path, RecordT], ...]:
        return tuple(
            (path, self.load(path, model_type))
            for path in self.list_paths(
                contract_id=contract_id,
                period=period,
                run_id=run_id,
                kind=kind,
            )
        )

    def latest[RecordT: BaseModel](
        self,
        *,
        contract_id: str,
        period: str,
        run_id: str,
        kind: str,
        model_type: type[RecordT],
    ) -> tuple[Path, RecordT] | None:
        records = self.list_records(
            contract_id=contract_id,
            period=period,
            run_id=run_id,
            kind=kind,
            model_type=model_type,
        )
        return records[-1] if records else None

    def find_by_fingerprint[RecordT: BaseModel](
        self,
        *,
        contract_id: str,
        period: str,
        run_id: str,
        kind: str,
        model_type: type[RecordT],
        fingerprint: str,
    ) -> tuple[Path, RecordT] | None:
        matches: list[tuple[Path, RecordT]] = []
        for path, record in self.list_records(
            contract_id=contract_id,
            period=period,
            run_id=run_id,
            kind=kind,
            model_type=model_type,
        ):
            if getattr(record, "input_fingerprint_sha256", None) == fingerprint:
                matches.append((path, record))
        return matches[-1] if matches else None

    def verify_all(
        self,
        *,
        contract_id: str,
        period: str,
        run_id: str,
    ) -> tuple[str, ...]:
        """Valida todos los registros tipados y reporta errores sin mutarlos."""

        errors: list[str] = []
        for kind, model_type in _RECORD_MODELS.items():
            for path in self.list_paths(
                contract_id=contract_id,
                period=period,
                run_id=run_id,
                kind=kind,
            ):
                try:
                    self.load(path, model_type)
                except (OSError, ValueError, DataContractError) as exc:
                    errors.append(f"{path.as_posix()}: {exc}")
        return tuple(errors)

    def existing_hashes(self, paths: Iterable[Path]) -> dict[str, str]:
        return {path.as_posix(): sha256_file(path) for path in paths if path.is_file()}


__all__ = ["LifecycleRepository"]
