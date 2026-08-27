"""E/S streaming para artefactos contractuales CNE."""

from __future__ import annotations

import csv
import os
import tempfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter

from pydantic import ValidationError

from ..domain.contractual_artifacts import ContractualArtifact
from ..domain.errors import DataContractError
from .csv_io import csv_encoding


@dataclass(frozen=True, slots=True)
class ContractualWriteMetrics:
    rows: int
    elapsed_seconds: float
    rows_per_second: float
    size_bytes: int


def iter_contractual_csv[ContractualT: ContractualArtifact](
    path: Path,
    model_type: type[ContractualT],
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
) -> Iterator[ContractualT]:
    if not path.is_file():
        raise FileNotFoundError(f"No existe artefacto contractual: {path.resolve()}")
    with path.open("r", encoding=csv_encoding(encoding), errors="strict", newline="") as file:
        reader = csv.DictReader(file, delimiter=delimiter)
        observed = list(reader.fieldnames or ())
        expected = list(model_type.csv_fields())
        if observed != expected:
            raise DataContractError(
                f"Encabezado incompatible con {model_type.schema_id} en {path}: "
                f"observado={observed}; esperado={expected}."
            )
        for row_number, row in enumerate(reader, start=2):
            try:
                yield model_type.model_validate(dict(row))
            except ValidationError as exc:
                raise DataContractError(
                    f"Fila {row_number} inválida para {model_type.schema_id} en {path}: {exc}"
                ) from exc


def write_contractual_csv_atomic[ContractualT: ContractualArtifact](
    path: Path,
    model_type: type[ContractualT],
    records: Iterable[ContractualT],
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
    io_buffer_bytes: int = 8 * 1024 * 1024,
) -> ContractualWriteMetrics:
    destination = path.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.", suffix=".tmp", dir=destination.parent, text=True
    )
    temporary = Path(temporary_name)
    started = perf_counter()
    row_count = 0
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="", buffering=io_buffer_bytes) as file:
            writer = csv.DictWriter(
                file, fieldnames=model_type.csv_fields(), delimiter=delimiter, lineterminator="\n"
            )
            writer.writeheader()
            for record in records:
                if not isinstance(record, model_type):
                    raise DataContractError(
                        f"Se esperaba {model_type.__name__} y se recibió {type(record).__name__}."
                    )
                writer.writerow(record.to_csv_row())
                row_count += 1
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    elapsed = max(perf_counter() - started, 1e-9)
    return ContractualWriteMetrics(
        rows=row_count,
        elapsed_seconds=elapsed,
        rows_per_second=row_count / elapsed,
        size_bytes=destination.stat().st_size,
    )


__all__ = [
    "ContractualWriteMetrics",
    "iter_contractual_csv",
    "write_contractual_csv_atomic",
]
