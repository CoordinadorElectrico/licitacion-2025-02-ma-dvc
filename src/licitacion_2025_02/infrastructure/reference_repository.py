"""Repositorios de datasets oficiales de referencia con control de integridad."""

from __future__ import annotations

import csv
from pathlib import Path

from pydantic import ValidationError

from ..domain.errors import (
    DuplicateRecordError,
    ReferenceDataError,
    ReferenceIntegrityError,
)
from ..domain.reference_data import (
    CpiDatasetConfig,
    CpiObservation,
    ModulationDatasetConfig,
    ModulationFactor,
)
from .csv_io import normalize_header
from .hashing import sha256_file


def _resolve_reference_path(repo_root: Path, relative_path: str) -> Path:
    path = (repo_root / relative_path).resolve()
    if not path.exists():
        raise ReferenceDataError(f"No existe el dataset de referencia: {path}")
    return path


def _validate_hash(path: Path, expected_sha256: str) -> None:
    observed = sha256_file(path)
    if observed != expected_sha256:
        raise ReferenceIntegrityError(
            "El hash SHA-256 del dataset no coincide con la configuración: "
            f"archivo={path}, esperado={expected_sha256}, observado={observed}."
        )


def _read_semicolon_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file, delimiter=";")
        if reader.fieldnames is None:
            raise ReferenceDataError(f"No se pudo leer el encabezado de {path}.")
        fieldnames = [normalize_header(name) for name in reader.fieldnames]
        rows: list[dict[str, str]] = []
        for raw in reader:
            rows.append(
                {
                    normalize_header(key): "" if value is None else str(value).strip()
                    for key, value in raw.items()
                    if key is not None
                }
            )
        return fieldnames, rows


def load_cpi_observations(
    repo_root: Path,
    config: CpiDatasetConfig,
) -> tuple[CpiObservation, ...]:
    """Carga la serie CPI y valida hash, esquema y unicidad mensual."""

    path = _resolve_reference_path(repo_root, config.path)
    _validate_hash(path, config.sha256)
    _fieldnames, rows = _read_semicolon_csv(path)

    observations: list[CpiObservation] = []
    for row_number, row in enumerate(rows, start=2):
        try:
            observations.append(CpiObservation.model_validate(row))
        except ValidationError as exc:
            raise ReferenceDataError(
                f"Fila CPI inválida en {path}, línea {row_number}: {exc}"
            ) from exc

    months = [item.month for item in observations]
    if len(months) != len(set(months)):
        raise DuplicateRecordError(f"El dataset CPI contiene meses duplicados: {path}")

    return tuple(sorted(observations, key=lambda item: item.month))


def load_modulation_factors(
    repo_root: Path,
    config: ModulationDatasetConfig,
) -> tuple[ModulationFactor, ...]:
    """Carga una tabla de modulación y valida hash, conteo y claves."""

    path = _resolve_reference_path(repo_root, config.path)
    _validate_hash(path, config.sha256)
    _fieldnames, rows = _read_semicolon_csv(path)

    factors: list[ModulationFactor] = []
    for row_number, row in enumerate(rows, start=2):
        try:
            factors.append(ModulationFactor.model_validate(row))
        except ValidationError as exc:
            raise ReferenceDataError(
                f"Factor de modulación inválido en {path}, línea {row_number}: {exc}"
            ) from exc

    if len(factors) != config.expected_record_count:
        raise ReferenceDataError(
            "La cantidad de factores no coincide con la configuración: "
            f"dataset={config.dataset_id}, observados={len(factors)}, "
            f"esperados={config.expected_record_count}."
        )

    keys = [item.canonical_key for item in factors]
    if len(keys) != len(set(keys)):
        raise DuplicateRecordError(
            f"La tabla de modulación contiene barras duplicadas: {config.dataset_id}."
        )

    return tuple(sorted(factors, key=lambda item: item.canonical_key))


__all__ = ["load_cpi_observations", "load_modulation_factors"]
