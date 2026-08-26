"""Carga estricta del maestro CSV de dimensiones contractuales."""

from __future__ import annotations

from pathlib import Path

from pydantic import ValidationError

from ..domain.contractual_dimensions import (
    ContractualDimensionCatalog,
    ContractualDimensionEntry,
)
from ..domain.errors import ConfigurationFormatError
from .csv_io import read_csv_dicts


def load_contractual_dimension_catalog(
    path: Path,
    *,
    contract_id: str,
    schema_version: str = "1.0.0",
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> ContractualDimensionCatalog:
    """Carga y valida el maestro contractual sin inferir bloques desde nombres."""

    resolved = path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"No existe maestro de dimensiones contractuales: {resolved}")

    rows = read_csv_dicts(
        resolved,
        delimiter=delimiter,
        encoding=encoding,
        normalize_keys=True,
    )
    expected = set(ContractualDimensionEntry.csv_fields())
    observed = set(rows[0]) if rows else set()
    if observed != expected:
        missing = sorted(expected - observed)
        extra = sorted(observed - expected)
        raise ConfigurationFormatError(
            "Columnas inválidas en maestro de dimensiones contractuales: "
            f"faltantes={missing}, adicionales={extra}."
        )

    try:
        entries = tuple(ContractualDimensionEntry.model_validate(row) for row in rows)
        return ContractualDimensionCatalog(
            schema_version=schema_version,
            contract_id=contract_id,
            entries=entries,
        )
    except ValidationError as exc:
        raise ConfigurationFormatError(
            f"Maestro contractual inválido en {resolved}:\n{exc}"
        ) from exc


__all__ = ["load_contractual_dimension_catalog"]
