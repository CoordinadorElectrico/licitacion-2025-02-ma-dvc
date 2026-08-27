"""E/S posicional de alto rendimiento para artefactos contractuales CNE."""

from __future__ import annotations

import csv
import os
import shutil
import tempfile
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Any, TextIO

from pydantic import ValidationError

from ..domain.contractual_artifacts import ContractualArtifact
from ..domain.errors import DataContractError
from .csv_io import csv_encoding

DEFAULT_IO_BUFFER_BYTES = 8 * 1024 * 1024
DEFAULT_BATCH_ROWS = 16_384
DEFAULT_VALIDATE_FIRST_ROWS = 32
DEFAULT_VALIDATE_EVERY_ROWS = 250_000


@dataclass(frozen=True, slots=True)
class PositionalReadMetrics:
    rows: int
    validated_rows: int
    elapsed_seconds: float
    rows_per_second: float


@dataclass(frozen=True, slots=True)
class PositionalWriteMetrics:
    rows: int
    validated_rows: int
    elapsed_seconds: float
    rows_per_second: float
    size_bytes: int


@dataclass(frozen=True, slots=True)
class ContractualLayout:
    fields: tuple[str, ...]
    positions: dict[str, int]

    @classmethod
    def for_model(cls, model_type: type[ContractualArtifact]) -> ContractualLayout:
        fields = tuple(model_type.csv_fields())
        return cls(fields=fields, positions={name: index for index, name in enumerate(fields)})

    def index(self, field: str) -> int:
        try:
            return self.positions[field]
        except KeyError as exc:  # pragma: no cover - contrato interno
            raise DataContractError(f"Campo contractual no configurado: {field}.") from exc


@contextmanager
def open_contractual_rows(
    path: Path,
    model_type: type[ContractualArtifact],
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
    io_buffer_bytes: int = DEFAULT_IO_BUFFER_BYTES,
    validate_first_rows: int = DEFAULT_VALIDATE_FIRST_ROWS,
    validate_every_rows: int = DEFAULT_VALIDATE_EVERY_ROWS,
) -> Iterator[tuple[ContractualLayout, Iterator[list[str]]]]:
    """Abre un CSV contractual y valida solo una muestra sistemática."""

    if not path.is_file():
        raise FileNotFoundError(f"No existe artefacto contractual: {path.resolve()}")
    layout = ContractualLayout.for_model(model_type)
    file: TextIO = path.open(
        "r",
        encoding=csv_encoding(encoding),
        errors="strict",
        newline="",
        buffering=io_buffer_bytes,
    )
    try:
        reader = csv.reader(file, delimiter=delimiter)
        try:
            observed = next(reader)
        except StopIteration as exc:
            raise DataContractError(f"CSV contractual vacío: {path}.") from exc
        if tuple(observed) != layout.fields:
            raise DataContractError(
                f"Encabezado incompatible con {model_type.schema_id} en {path}: "
                f"observado={observed}; esperado={list(layout.fields)}."
            )

        def rows() -> Iterator[list[str]]:
            for row_number, row in enumerate(reader, start=2):
                if len(row) != len(layout.fields):
                    raise DataContractError(
                        f"Fila {row_number} de {model_type.schema_id} tiene {len(row)} "
                        f"columnas; se esperaban {len(layout.fields)}."
                    )
                logical_index = row_number - 1
                should_validate = logical_index <= validate_first_rows or (
                    validate_every_rows > 0 and logical_index % validate_every_rows == 0
                )
                if should_validate:
                    try:
                        model_type.model_validate(dict(zip(layout.fields, row, strict=True)))
                    except ValidationError as exc:
                        raise DataContractError(
                            f"Fila {row_number} inválida para {model_type.schema_id} en "
                            f"{path}: {exc}"
                        ) from exc
                yield row

        yield layout, rows()
    finally:
        file.close()


def write_contractual_rows_atomic(
    path: Path,
    model_type: type[ContractualArtifact],
    rows: Iterable[Sequence[Any]],
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
    io_buffer_bytes: int = DEFAULT_IO_BUFFER_BYTES,
    batch_rows: int = DEFAULT_BATCH_ROWS,
    validate_first_rows: int = DEFAULT_VALIDATE_FIRST_ROWS,
    validate_every_rows: int = 10_000,
    fsync: bool = True,
) -> PositionalWriteMetrics:
    """Escribe tuplas canónicas y valida una muestra, sin modelos por fila."""

    if batch_rows < 1:
        raise ValueError("batch_rows debe ser positivo.")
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
    count = 0
    validated = 0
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
            for count, source_row in enumerate(rows, start=1):
                values = tuple(source_row)
                if len(values) != len(fields):
                    raise DataContractError(
                        f"Fila {count} de {model_type.schema_id} tiene {len(values)} "
                        f"columnas; se esperaban {len(fields)}."
                    )
                should_validate = count <= validate_first_rows or (
                    validate_every_rows > 0 and count % validate_every_rows == 0
                )
                if should_validate:
                    try:
                        model_type.model_validate(dict(zip(fields, values, strict=True)))
                    except ValidationError as exc:
                        raise DataContractError(
                            f"Fila {count} inválida para {model_type.schema_id}: {exc}"
                        ) from exc
                    validated += 1
                batch.append(values)
                if len(batch) >= batch_rows:
                    writer.writerows(batch)
                    batch.clear()
            if batch:
                writer.writerows(batch)
            file.flush()
            if fsync:
                os.fsync(file.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise

    elapsed = max(perf_counter() - started, 1e-9)
    return PositionalWriteMetrics(
        rows=count,
        validated_rows=validated,
        elapsed_seconds=elapsed,
        rows_per_second=count / elapsed,
        size_bytes=destination.stat().st_size,
    )


def concatenate_contractual_csv_atomic[ContractualT: ContractualArtifact](
    destination: Path,
    model_type: type[ContractualT],
    sources: Sequence[Path],
    *,
    row_counts: Sequence[int] | None = None,
    delimiter: str = ";",
    encoding: str = "utf-8",
    io_buffer_bytes: int = 16 * 1024 * 1024,
    fsync: bool = True,
) -> PositionalWriteMetrics:
    """Concatena fragmentos contractuales preservando bytes y un solo encabezado."""

    if not sources:
        raise ValueError("sources no puede estar vacío.")
    if row_counts is not None and len(row_counts) != len(sources):
        raise ValueError("row_counts debe tener el mismo largo que sources.")
    expected_header = (delimiter.join(model_type.csv_fields()) + "\n").encode(encoding)
    target = destination.resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=target.parent
    )
    temporary = Path(temporary_name)
    started = perf_counter()
    total_rows = 0
    try:
        with os.fdopen(fd, "wb", buffering=io_buffer_bytes) as output:
            output.write(expected_header)
            for source_index, source in enumerate(sources):
                source_path = source.resolve()
                if not source_path.is_file():
                    raise FileNotFoundError(f"No existe fragmento contractual: {source_path}")
                with source_path.open("rb", buffering=io_buffer_bytes) as input_file:
                    observed_header = input_file.readline()
                    if observed_header != expected_header:
                        raise DataContractError(
                            f"Encabezado incompatible en fragmento {source_path}."
                        )
                    shutil.copyfileobj(input_file, output, length=io_buffer_bytes)
                if row_counts is None:
                    with source_path.open(
                        "r", encoding=encoding, errors="strict", newline=""
                    ) as count_file:
                        next(count_file, None)
                        total_rows += sum(1 for _ in count_file)
                else:
                    total_rows += int(row_counts[source_index])
            output.flush()
            if fsync:
                os.fsync(output.fileno())
        os.replace(temporary, target)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    elapsed = max(perf_counter() - started, 1e-9)
    return PositionalWriteMetrics(
        rows=total_rows,
        validated_rows=0,
        elapsed_seconds=elapsed,
        rows_per_second=total_rows / elapsed if total_rows else 0.0,
        size_bytes=target.stat().st_size,
    )


__all__ = [
    "ContractualLayout",
    "PositionalReadMetrics",
    "PositionalWriteMetrics",
    "concatenate_contractual_csv_atomic",
    "open_contractual_rows",
    "write_contractual_rows_atomic",
]
