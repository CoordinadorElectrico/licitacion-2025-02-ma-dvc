"""Entrada/salida y validación de artefactos tabulares versionados."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from pathlib import Path

from pydantic import ValidationError

from ..domain.artifacts import ArtifactModel
from ..domain.errors import DataContractError
from .csv_io import open_csv_reader, write_csv


def validate_artifact_header[ArtifactT: ArtifactModel](
    observed: list[str],
    model_type: type[ArtifactT],
    *,
    source: Path,
) -> None:
    """Exige que un CSV canónico tenga exactamente el orden de columnas esperado."""

    expected = list(model_type.csv_fields())
    if observed != expected:
        missing = [field for field in expected if field not in observed]
        extra = [field for field in observed if field not in expected]
        raise DataContractError(
            f"Encabezado incompatible con {model_type.schema_id} en {source}. "
            f"Faltantes={missing}; extras={extra}; "
            f"observado={observed}; esperado={expected}."
        )


def write_artifact_csv[ArtifactT: ArtifactModel](
    path: Path,
    model_type: type[ArtifactT],
    records: Iterable[ArtifactT],
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
    atomic: bool = True,
) -> None:
    """Escribe un artefacto CSV con schema, orden y tipos canónicos."""

    def serialized_rows() -> Iterator[dict[str, object]]:
        for record in records:
            if not isinstance(record, model_type):
                raise DataContractError(
                    f"Se esperaba {model_type.__name__} y se recibió {type(record).__name__}."
                )
            yield record.to_csv_row()

    write_csv(
        path,
        model_type.csv_fields(),
        serialized_rows(),
        delimiter,
        encoding=encoding,
        extrasaction="raise",
        atomic=atomic,
    )


def iter_artifact_csv[ArtifactT: ArtifactModel](
    path: Path,
    model_type: type[ArtifactT],
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Iterator[ArtifactT]:
    """Lee y valida un artefacto CSV fila por fila."""

    if not path.is_file():
        raise FileNotFoundError(f"No existe artefacto: {path.resolve()}")

    with open_csv_reader(path, delimiter=delimiter, encoding=encoding) as reader:
        validate_artifact_header(list(reader.fieldnames or ()), model_type, source=path)
        for row_number, row in enumerate(reader, start=2):
            try:
                yield model_type.model_validate(dict(row))
            except ValidationError as exc:
                raise DataContractError(
                    f"Fila {row_number} inválida para {model_type.schema_id} en {path}: {exc}"
                ) from exc


def read_artifact_csv[ArtifactT: ArtifactModel](
    path: Path,
    model_type: type[ArtifactT],
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> list[ArtifactT]:
    """Lee un artefacto completo cuando su volumen permite memoria."""

    return list(
        iter_artifact_csv(
            path,
            model_type,
            delimiter=delimiter,
            encoding=encoding,
        )
    )


__all__ = [
    "iter_artifact_csv",
    "read_artifact_csv",
    "validate_artifact_header",
    "write_artifact_csv",
]
