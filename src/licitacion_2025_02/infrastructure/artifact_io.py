"""Entrada/salida y validación de artefactos tabulares versionados."""

from __future__ import annotations

import csv
import os
import tempfile
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Any

from pydantic import ValidationError

from ..domain.artifacts import ArtifactModel
from ..domain.errors import DataContractError
from .csv_io import open_csv_reader, write_csv


@dataclass(frozen=True, slots=True)
class ArtifactWriteMetrics:
    """Métricas de una escritura canónica de alto rendimiento."""

    rows: int
    validated_rows: int
    elapsed_seconds: float
    rows_per_second: float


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


def write_artifact_rows_atomic[ArtifactT: ArtifactModel](
    path: Path,
    model_type: type[ArtifactT],
    rows: Iterable[Sequence[Any]],
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
    io_buffer_bytes: int = 8 * 1024 * 1024,
    batch_rows: int = 8_192,
    validate_first_rows: int = 32,
    validate_every_rows: int = 10_000,
) -> ArtifactWriteMetrics:
    """Escribe filas posicionales con validación sistemática y reemplazo atómico.

    La función está destinada a fronteras voluminosas cuyos valores ya fueron
    validados por las reglas determinísticas del dominio. Verifica el ancho de
    todas las filas y ejecuta el contrato Pydantic sobre una muestra inicial y
    periódica, evitando recrear modelos para cada registro.
    """

    if io_buffer_bytes < 64 * 1024:
        raise ValueError("io_buffer_bytes debe ser al menos 65536.")
    if batch_rows <= 0:
        raise ValueError("batch_rows debe ser mayor que cero.")
    if validate_first_rows < 0 or validate_every_rows < 0:
        raise ValueError("Los parámetros de validación no pueden ser negativos.")

    destination = path.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    fields = tuple(model_type.csv_fields())
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".tmp",
        dir=destination.parent,
        text=True,
    )
    temporary = Path(temporary_name)
    started = perf_counter()
    row_count = 0
    validated_count = 0
    batch: list[tuple[Any, ...]] = []

    try:
        with os.fdopen(
            fd,
            "w",
            encoding=encoding,
            newline="",
            buffering=io_buffer_bytes,
        ) as file:
            writer = csv.writer(file, delimiter=delimiter, lineterminator="\n")
            writer.writerow(fields)
            for row_count, source_row in enumerate(rows, start=1):
                values = tuple(source_row)
                if len(values) != len(fields):
                    raise DataContractError(
                        f"Fila {row_count} de {model_type.schema_id} tiene "
                        f"{len(values)} columnas; se esperaban {len(fields)}."
                    )
                should_validate = row_count <= validate_first_rows or (
                    validate_every_rows > 0 and row_count % validate_every_rows == 0
                )
                if should_validate:
                    try:
                        model_type.model_validate(dict(zip(fields, values, strict=True)))
                    except ValidationError as exc:
                        raise DataContractError(
                            f"Fila {row_count} inválida para {model_type.schema_id}: {exc}"
                        ) from exc
                    validated_count += 1
                batch.append(values)
                if len(batch) >= batch_rows:
                    writer.writerows(batch)
                    batch.clear()
            if batch:
                writer.writerows(batch)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise

    elapsed = max(perf_counter() - started, 1e-9)
    return ArtifactWriteMetrics(
        rows=row_count,
        validated_rows=validated_count,
        elapsed_seconds=elapsed,
        rows_per_second=row_count / elapsed,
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


def iter_artifact_rows_positional[ArtifactT: ArtifactModel](
    path: Path,
    model_type: type[ArtifactT],
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
    io_buffer_bytes: int = 8 * 1024 * 1024,
    validate_first_rows: int = 32,
    validate_every_rows: int = 250_000,
) -> Iterator[tuple[str, ...]]:
    """Lee filas posicionales validando schema y una muestra sistemática."""

    if not path.is_file():
        raise FileNotFoundError(f"No existe artefacto: {path.resolve()}")
    fields = tuple(model_type.csv_fields())
    with path.open(
        "r",
        encoding=encoding,
        errors="strict",
        newline="",
        buffering=io_buffer_bytes,
    ) as file:
        reader = csv.reader(file, delimiter=delimiter)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise DataContractError(f"Artefacto vacío: {path}.") from exc
        validate_artifact_header(list(header), model_type, source=path)
        for row_number, row in enumerate(reader, start=1):
            if len(row) != len(fields):
                raise DataContractError(
                    f"Fila {row_number + 1} de {model_type.schema_id} tiene "
                    f"{len(row)} columnas; se esperaban {len(fields)}."
                )
            should_validate = row_number <= validate_first_rows or (
                validate_every_rows > 0 and row_number % validate_every_rows == 0
            )
            if should_validate:
                try:
                    model_type.model_validate(dict(zip(fields, row, strict=True)))
                except ValidationError as exc:
                    raise DataContractError(
                        f"Fila {row_number + 1} inválida para {model_type.schema_id} "
                        f"en {path}: {exc}"
                    ) from exc
            yield tuple(row)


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
    "ArtifactWriteMetrics",
    "iter_artifact_csv",
    "iter_artifact_rows_positional",
    "read_artifact_csv",
    "validate_artifact_header",
    "write_artifact_csv",
    "write_artifact_rows_atomic",
]
