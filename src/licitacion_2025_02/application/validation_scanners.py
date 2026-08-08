"""Escáneres streaming para controles formales sobre artefactos voluminosos."""

from __future__ import annotations

import csv
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter

from pydantic import ValidationError

from ..domain.artifacts import ArtifactModel
from ..domain.validation import ValidationPolicy
from ..infrastructure.csv_io import csv_encoding

RowValidator = Callable[[Mapping[str, str], int], str | None]


class CsvRowView(Mapping[str, str]):
    """Vista sin copia sobre una fila posicional y un índice de encabezados."""

    __slots__ = ("_header", "_index", "_row")

    def __init__(
        self,
        header: tuple[str, ...],
        index: dict[str, int],
        row: list[str],
    ) -> None:
        self._header = header
        self._index = index
        self._row = row

    def __getitem__(self, key: str) -> str:
        return self._row[self._index[key]]

    def __iter__(self) -> Iterator[str]:
        return iter(self._header)

    def __len__(self) -> int:
        return len(self._header)


@dataclass(slots=True)
class ArtifactScanResult:
    """Resultado compacto de inspeccionar un artefacto canónico."""

    path: Path
    row_count: int = 0
    sampled_rows: int = 0
    invalid_rows: int = 0
    duplicate_keys: int = 0
    periods: set[str] = field(default_factory=set)
    zones: set[str] = field(default_factory=set)
    interval_keys: set[str] = field(default_factory=set)
    examples: list[str] = field(default_factory=list)
    header_valid: bool = True
    observed_header: tuple[str, ...] = ()
    elapsed_seconds: float = 0.0
    rows_per_second: float = 0.0

    @property
    def valid(self) -> bool:
        return self.header_valid and self.invalid_rows == 0


def scan_artifact_csv[ArtifactT: ArtifactModel](
    path: Path,
    model_type: type[ArtifactT],
    policy: ValidationPolicy,
    *,
    key_fields: tuple[str, ...] = (),
    track_intervals: bool = False,
    row_validator: RowValidator | None = None,
    validate_all_rows: bool = False,
) -> ArtifactScanResult:
    """Inspecciona un CSV canónico sin cargarlo completo en memoria.

    Las invariantes de ``row_validator`` se ejecutan sobre todas las filas. El
    modelo Pydantic se aplica a la muestra inicial/periódica configurada, salvo
    que ``validate_all_rows`` se habilite explícitamente.
    """

    result = ArtifactScanResult(path=path.resolve())
    if not path.is_file():
        result.header_valid = False
        result.examples.append(f"No existe el artefacto: {path.resolve()}")
        return result

    started = perf_counter()
    seen_keys: set[tuple[str, ...]] = set()
    expected_header = tuple(model_type.csv_fields())
    with path.open(
        "r",
        encoding=csv_encoding(policy.scan.encoding),
        errors="strict",
        newline="",
        buffering=policy.scan.io_buffer_bytes,
    ) as stream:
        reader = csv.reader(stream, delimiter=policy.scan.delimiter)
        try:
            observed_header = tuple(next(reader))
        except StopIteration:
            result.header_valid = False
            result.examples.append("El artefacto está vacío.")
            return result
        result.observed_header = observed_header
        if observed_header != expected_header:
            result.header_valid = False
            result.examples.append(
                f"Encabezado incompatible: observado={observed_header}; esperado={expected_header}."
            )
            return result
        index = {name: position for position, name in enumerate(observed_header)}
        key_positions = tuple(index[field] for field in key_fields)
        period_position = index.get("periodo")
        zone_position = index.get("zona")
        interval_position = index.get("intervalo_operacional")

        for row_number, row in enumerate(reader, start=2):
            result.row_count += 1
            if len(row) != len(observed_header):
                result.invalid_rows += 1
                if len(result.examples) < policy.scan.max_examples:
                    result.examples.append(
                        f"fila {row_number}: columnas={len(row)}, esperado={len(observed_header)}"
                    )
                continue
            if period_position is not None:
                period = row[period_position].strip()
                if period:
                    result.periods.add(period)
            if zone_position is not None:
                zone = row[zone_position].strip().upper()
                if zone:
                    result.zones.add(zone)
            if track_intervals and interval_position is not None:
                interval = row[interval_position].strip()
                if interval:
                    result.interval_keys.add(interval)
            if key_positions:
                key = tuple(row[position].strip() for position in key_positions)
                if key in seen_keys:
                    result.duplicate_keys += 1
                else:
                    seen_keys.add(key)

            view = CsvRowView(observed_header, index, row)
            error: str | None = None
            if row_validator is not None:
                try:
                    error = row_validator(view, row_number)
                except (ArithmeticError, KeyError, TypeError, ValueError) as exc:
                    error = str(exc)

            should_validate = validate_all_rows or (
                result.row_count <= policy.scan.sample_first_rows
                or result.row_count % policy.scan.sample_every_rows == 0
            )
            if should_validate:
                result.sampled_rows += 1
                try:
                    model_type.model_validate(dict(view))
                except ValidationError as exc:
                    error = error or f"schema {model_type.schema_id}: {exc}"

            if error is not None:
                result.invalid_rows += 1
                if len(result.examples) < policy.scan.max_examples:
                    result.examples.append(f"fila {row_number}: {error}")

    result.elapsed_seconds = perf_counter() - started
    if result.elapsed_seconds > 0:
        result.rows_per_second = result.row_count / result.elapsed_seconds
    return result


__all__ = ["ArtifactScanResult", "CsvRowView", "RowValidator", "scan_artifact_csv"]
