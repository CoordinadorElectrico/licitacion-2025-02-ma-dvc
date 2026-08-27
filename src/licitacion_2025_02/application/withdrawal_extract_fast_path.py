"""Extracción posicional y paralela de retiros regulados."""

from __future__ import annotations

import csv
import logging
import multiprocessing
import os
import shutil
import tempfile
from collections import Counter, defaultdict
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Any

from ..domain.errors import DataContractError
from ..infrastructure.csv_io import csv_encoding, normalize_header
from ..infrastructure.process_memory import effective_worker_count

LOGGER = logging.getLogger("dvc_extract_retiros")


@dataclass(frozen=True, slots=True)
class ExtractionWorkerPlan:
    source_path: str
    temporary_path: str
    source_fields: tuple[str, ...]
    output_fields: tuple[str, ...]
    target_owners: frozenset[str]
    tipo_values: frozenset[str]
    delimiter: str
    encoding: str
    progress_every_rows: int
    io_buffer_bytes: int
    batch_rows: int


@dataclass(frozen=True, slots=True)
class ExtractionWorkerResult:
    source_path: str
    temporary_path: str
    rows_read: int
    rows_extracted: int
    rows_filtered_by_tipo: int
    rows_filtered_by_owner: int
    blank_key_rows: int
    blank_energy_rows: int
    unique_withdrawals: tuple[str, ...]
    key_records: tuple[tuple[str, str, str], ...]
    owners_rows: dict[str, int]
    owners_keys: dict[str, tuple[str, ...]]
    zones_rows: dict[str, int]
    zones_keys: dict[str, tuple[str, ...]]
    resolved_columns: dict[str, str]
    min_quarter: int | None
    max_quarter: int | None
    quarter_counts: dict[int, int]
    elapsed_seconds: float


def _parse_int_like(value: str, *, field_name: str) -> int:
    text = value.strip()
    if not text:
        raise DataContractError(f"{field_name} está vacío.")
    try:
        return int(text)
    except ValueError:
        try:
            parsed = float(text.replace(",", "."))
        except ValueError as exc:
            raise DataContractError(f"{field_name} no es numérico: {value!r}.") from exc
        if not parsed.is_integer():
            raise DataContractError(f"{field_name} no es entero: {value!r}.") from None
        return int(parsed)


def _resolve_positions(
    header: Sequence[str],
    source_fields: Sequence[str],
) -> tuple[dict[str, int], tuple[str, ...]]:
    normalized: dict[str, int] = {}
    for index, name in enumerate(header):
        key = normalize_header(name)
        if key in normalized:
            raise DataContractError(f"Encabezado duplicado después de normalización: {name!r}.")
        normalized[key] = index

    aliases = {
        "nombre_barra": "nombre_barra",
        "tension": "tension",
        "clave": "clave",
        "cuarto_de_hora": "cuarto_hora",
        "fecha_medicion": "fecha_medicion",
        "descripcion": "descripcion",
        "medida_3": "medida_3",
        "zona": "zona",
        "nombre_corto": "nombre_corto",
        "tipo": "tipo",
    }
    positions: dict[str, int] = {}
    missing: list[str] = []
    for field in source_fields:
        normalized_field = normalize_header(field)
        canonical = aliases.get(normalized_field, normalized_field)
        position = normalized.get(normalized_field)
        if position is None:
            # Allow canonical header aliases from external files.
            position = normalized.get(canonical)
        if position is None:
            missing.append(field)
        else:
            positions[field] = position
    if missing:
        raise DataContractError(
            f"Faltan columnas requeridas: {sorted(missing)}; observadas={list(header)}."
        )
    return positions, tuple(header)


def _extract_source_worker(plan: ExtractionWorkerPlan) -> ExtractionWorkerResult:
    source_path = Path(plan.source_path)
    temporary_path = Path(plan.temporary_path)
    started = perf_counter()
    rows_read = 0
    rows_extracted = 0
    rows_filtered_by_tipo = 0
    rows_filtered_by_owner = 0
    blank_key_rows = 0
    blank_energy_rows = 0
    unique: set[str] = set()
    key_records: set[tuple[str, str, str]] = set()
    owners_rows: Counter[str] = Counter()
    owners_keys: defaultdict[str, set[str]] = defaultdict(set)
    zones_rows: Counter[str] = Counter()
    zones_keys: defaultdict[str, set[str]] = defaultdict(set)
    quarter_counts: Counter[int] = Counter()
    min_quarter: int | None = None
    max_quarter: int | None = None
    batch: list[tuple[Any, ...]] = []

    with (
        source_path.open(
            "r",
            encoding=csv_encoding(plan.encoding),
            errors="replace",
            newline="",
            buffering=plan.io_buffer_bytes,
        ) as source_file,
        temporary_path.open(
            "w",
            encoding="utf-8",
            errors="strict",
            newline="",
            buffering=plan.io_buffer_bytes,
        ) as output_file,
    ):
        reader = csv.reader(source_file, delimiter=plan.delimiter)
        try:
            header = next(reader)
        except StopIteration as exc:
            raise DataContractError(f"Archivo vacío: {source_path}.") from exc
        positions, _ = _resolve_positions(header, plan.source_fields)
        writer = csv.writer(output_file, delimiter=plan.delimiter, lineterminator="\r\n")

        pos_tension = positions["tension"]
        pos_key = positions["clave"]
        pos_quarter = positions["Cuarto de Hora"]
        pos_owner = positions["Nombre_Corto"]
        pos_type = positions["tipo"]
        pos_zone = positions.get("Zona", positions.get("zona"))
        if pos_zone is None:
            raise DataContractError(f"No se resolvió columna Zona en {source_path}.")
        pos_energy = positions["medida_3"]
        output_positions = tuple(positions[field] for field in plan.output_fields)

        for row in reader:
            rows_read += 1
            if len(row) != len(header):
                raise DataContractError(
                    f"Fila {rows_read + 1} con {len(row)} columnas; esperadas={len(header)} "
                    f"en {source_path}."
                )
            if row[pos_type].strip().upper() not in plan.tipo_values:
                rows_filtered_by_tipo += 1
                continue
            owner_raw = row[pos_owner].strip()
            if owner_raw.upper() not in plan.target_owners:
                rows_filtered_by_owner += 1
                continue

            _parse_int_like(row[pos_tension], field_name="tension")
            quarter = _parse_int_like(row[pos_quarter], field_name="Cuarto de Hora")
            # Preserva exactamente los textos fuente que escribía la ruta histórica;
            # tensión y QH se parsean solo para validar y medir.
            output_row = tuple(row[position].strip() for position in output_positions)
            batch.append(output_row)
            if len(batch) >= plan.batch_rows:
                writer.writerows(batch)
                batch.clear()

            rows_extracted += 1
            key = row[pos_key].strip()
            zone = row[pos_zone].strip()
            energy_text = row[pos_energy].strip()
            if not key:
                blank_key_rows += 1
            if not energy_text:
                blank_energy_rows += 1
            if key:
                unique.add(key)
                key_records.add((key, owner_raw, zone))
            owners_rows[owner_raw] += 1
            zones_rows[zone] += 1
            if key:
                owners_keys[owner_raw].add(key)
                zones_keys[zone].add(key)
            quarter_counts[quarter] += 1
            min_quarter = quarter if min_quarter is None else min(min_quarter, quarter)
            max_quarter = quarter if max_quarter is None else max(max_quarter, quarter)

            if plan.progress_every_rows > 0 and rows_read % plan.progress_every_rows == 0:
                elapsed = max(perf_counter() - started, 1e-9)
                print(
                    f"{source_path.name} · filas={rows_read:,} · "
                    f"velocidad={rows_read / elapsed:,.0f} filas/s",
                    flush=True,
                )

        if batch:
            writer.writerows(batch)
        output_file.flush()
        os.fsync(output_file.fileno())

    return ExtractionWorkerResult(
        source_path=str(source_path),
        temporary_path=str(temporary_path),
        rows_read=rows_read,
        rows_extracted=rows_extracted,
        rows_filtered_by_tipo=rows_filtered_by_tipo,
        rows_filtered_by_owner=rows_filtered_by_owner,
        blank_key_rows=blank_key_rows,
        blank_energy_rows=blank_energy_rows,
        unique_withdrawals=tuple(sorted(unique)),
        key_records=tuple(sorted(key_records)),
        owners_rows=dict(owners_rows),
        owners_keys={key: tuple(sorted(values)) for key, values in owners_keys.items()},
        zones_rows=dict(zones_rows),
        zones_keys={key: tuple(sorted(values)) for key, values in zones_keys.items()},
        resolved_columns={field: header[index] for field, index in positions.items()},
        min_quarter=min_quarter,
        max_quarter=max_quarter,
        quarter_counts=dict(quarter_counts),
        elapsed_seconds=max(perf_counter() - started, 1e-9),
    )


def extract_withdrawals_fast(
    *,
    input_paths: Sequence[Path],
    output_path: Path,
    source_fields: Sequence[str],
    output_fields: Sequence[str],
    target_owners: set[str],
    tipo_values: set[str] | None = None,
    delimiter: str,
    encoding: str,
    progress_every_rows: int,
    workers: int = 2,
    io_buffer_bytes: int = 16 * 1024 * 1024,
    batch_rows: int = 16_384,
) -> dict[str, Any]:
    """Extrae dos fuentes en paralelo y concatena en orden determinista."""

    if not input_paths:
        raise DataContractError("No hay fuentes de retiros configuradas.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    started = perf_counter()
    normalized_owners = frozenset(value.strip().upper() for value in target_owners)
    resolved_tipo_values = tipo_values or {"R"}
    worker_count = effective_worker_count(workers, upper_bound=len(input_paths))
    temporary_dir = Path(tempfile.mkdtemp(prefix=".retiros-fast-", dir=output_path.parent))
    final_tmp = output_path.with_suffix(output_path.suffix + ".tmp")
    plans = [
        ExtractionWorkerPlan(
            source_path=str(path.resolve()),
            temporary_path=str(temporary_dir / f"source-{index:02d}.csv"),
            source_fields=tuple(source_fields),
            output_fields=tuple(output_fields),
            target_owners=normalized_owners,
            tipo_values=frozenset(value.strip().upper() for value in resolved_tipo_values),
            delimiter=delimiter,
            encoding=encoding,
            progress_every_rows=progress_every_rows,
            io_buffer_bytes=io_buffer_bytes,
            batch_rows=batch_rows,
        )
        for index, path in enumerate(input_paths)
    ]

    try:
        if worker_count == 1:
            results = [_extract_source_worker(plan) for plan in plans]
        else:
            context = multiprocessing.get_context("spawn")
            with ProcessPoolExecutor(
                max_workers=worker_count,
                mp_context=context,
            ) as executor:
                futures = [executor.submit(_extract_source_worker, plan) for plan in plans]
                results = [future.result() for future in futures]

        with final_tmp.open(
            "w",
            encoding="utf-8",
            newline="",
            buffering=io_buffer_bytes,
        ) as destination:
            writer = csv.writer(destination, delimiter=delimiter, lineterminator="\r\n")
            writer.writerow(output_fields)
            destination.flush()
            for result in results:
                with Path(result.temporary_path).open(
                    "r",
                    encoding="utf-8",
                    newline="",
                    buffering=io_buffer_bytes,
                ) as source:
                    shutil.copyfileobj(source, destination, length=io_buffer_bytes)
            destination.flush()
            os.fsync(destination.fileno())
        os.replace(final_tmp, output_path)
    except BaseException:
        final_tmp.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(temporary_dir, ignore_errors=True)

    total_read = sum(result.rows_read for result in results)
    total_extracted = sum(result.rows_extracted for result in results)
    unique = {key for result in results for key in result.unique_withdrawals}
    key_records = {key for result in results for key in result.key_records}
    owner_rows: Counter[str] = Counter()
    owner_keys: defaultdict[str, set[str]] = defaultdict(set)
    zone_rows: Counter[str] = Counter()
    zone_keys: defaultdict[str, set[str]] = defaultdict(set)
    quarter_counts: Counter[int] = Counter()
    input_records: list[dict[str, Any]] = []
    for result in results:
        owner_rows.update(result.owners_rows)
        for owner, keys in result.owners_keys.items():
            owner_keys[owner].update(keys)
        zone_rows.update(result.zones_rows)
        for zone, keys in result.zones_keys.items():
            zone_keys[zone].update(keys)
        quarter_counts.update(result.quarter_counts)
        path = Path(result.source_path)
        input_records.append(
            {
                "path": str(path),
                "rows_read": result.rows_read,
                "rows_extracted": result.rows_extracted,
                "rows_filtered_by_tipo": result.rows_filtered_by_tipo,
                "rows_filtered_by_owner": result.rows_filtered_by_owner,
                "size_bytes": path.stat().st_size,
                "elapsed_seconds": result.elapsed_seconds,
                "source_columns_resolved": result.resolved_columns,
            }
        )

    distinct_quarters = sorted(quarter_counts)
    min_frequency = min(quarter_counts.values()) if quarter_counts else 0
    max_frequency = max(quarter_counts.values()) if quarter_counts else 0
    anomalies = [
        quarter for quarter, count in sorted(quarter_counts.items()) if count != max_frequency
    ]
    elapsed = max(perf_counter() - started, 1e-9)
    return {
        "rows_read": total_read,
        "rows_extracted": total_extracted,
        "blank_key_rows": sum(result.blank_key_rows for result in results),
        "blank_energy_rows": sum(result.blank_energy_rows for result in results),
        "unique_withdrawals": len(unique),
        "key_records": sorted(key_records, key=lambda item: (item[1], item[2], item[0])),
        "owners": {
            owner: {
                "rows": owner_rows[owner],
                "keys": len(owner_keys[owner]),
            }
            for owner in sorted(owner_rows)
        },
        "quarter_hour": {
            "min": min(distinct_quarters) if distinct_quarters else None,
            "max": max(distinct_quarters) if distinct_quarters else None,
            "distinct": len(distinct_quarters),
            "min_frequency": min_frequency,
            "max_frequency": max_frequency,
            "frequency_anomalies": anomalies,
        },
        "quarter_counts": dict(sorted(quarter_counts.items())),
        "zones": {
            zone: {"rows": zone_rows[zone], "keys": len(zone_keys[zone])}
            for zone in sorted(zone_rows)
        },
        "inputs": input_records,
        "elapsed_seconds": elapsed,
        "rows_per_second": total_read / elapsed,
        "workers": worker_count,
        "engine": "positional_parallel_sources_v2",
    }


__all__ = ["extract_withdrawals_fast"]
