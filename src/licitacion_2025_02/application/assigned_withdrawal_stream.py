"""Motor streaming de alto rendimiento para retiros asignados quinceminutales.

La ruta intensiva evita construir modelos Pydantic y diccionarios completos por
cada fila. Los contratos canónicos continúan siendo la frontera pública: el
encabezado es derivado de :class:`RetiroAsignadoIntervalV2` y una muestra
sistemática de filas se valida contra ese modelo durante la ejecución.
"""

from __future__ import annotations

import csv
import logging
import os
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from time import perf_counter
from typing import Any, TextIO

from ..domain.allocation import validate_assignment_factor
from ..domain.artifacts import RetiroAsignadoIntervalV2
from ..domain.errors import DataContractError
from ..domain.units import DecimalLike, decimal_to_text
from ..infrastructure.csv_io import csv_encoding

LOGGER = logging.getLogger("dvc_build_15min")

SCHEMA_VERSION = "2.0.0"
ARTIFACT_TYPE = "assigned_withdrawal_interval"
DEFAULT_IO_BUFFER_BYTES = 8 * 1024 * 1024
DEFAULT_BATCH_ROWS = 8_192
DEFAULT_PROGRESS_ROWS = 250_000
DEFAULT_VALIDATE_FIRST_ROWS = 32
DEFAULT_VALIDATE_EVERY_ROWS = 250_000


@dataclass(frozen=True, slots=True)
class OwnerAssignmentPlan:
    """Información estática validada para un propietario contractual."""

    zone: str
    method: str
    factor: Decimal
    factor_text: str


@dataclass(frozen=True, slots=True)
class SerializedInterval:
    """Identidad operacional pre-serializada para escritura CSV."""

    period: str
    operational_date: str
    operational_hour: int
    quarter_hour: int
    operational_month_hour: int
    operational_interval: str
    reference_timestamp: str
    ambiguous_timestamp: str

    def csv_values(self) -> tuple[Any, ...]:
        return (
            self.period,
            self.operational_date,
            self.operational_hour,
            self.quarter_hour,
            self.operational_month_hour,
            self.operational_interval,
            self.reference_timestamp,
            self.ambiguous_timestamp,
        )


@dataclass(slots=True)
class EntityStats:
    rows: int = 0
    keys: set[str] = field(default_factory=set)
    original_energy_kwh: Decimal = Decimal("0")
    assigned_energy_kwh: Decimal = Decimal("0")


@dataclass(frozen=True, slots=True)
class StreamingResult:
    """Métricas de la transformación streaming."""

    rows_read: int
    rows_z2: int
    rows_z3: int
    diagnostic_rows: int
    original_energy_kwh: Decimal
    assigned_energy_z2_kwh: Decimal
    assigned_energy_z3_kwh: Decimal
    invalid_by_reason: dict[str, int]
    factor_distribution: dict[str, int]
    quarter_counts: tuple[int, ...]
    observed_quarters_input: frozenset[int]
    observed_quarters_z2: frozenset[int]
    observed_quarters_z3: frozenset[int]
    owner_stats: dict[str, EntityStats]
    zone_stats: dict[str, EntityStats]
    elapsed_seconds: float
    rows_per_second: float
    validated_sample_rows: int


@dataclass(frozen=True, slots=True)
class InputColumns:
    bar: int
    tension: int
    key: int
    quarter_month: int
    measured_at: int
    description: int
    energy: int
    source_zone: int
    owner: int

    @classmethod
    def from_header(cls, header: Sequence[str]) -> InputColumns:
        positions: dict[str, int] = {}
        duplicates: set[str] = set()
        for index, name in enumerate(header):
            if name in positions:
                duplicates.add(name)
            positions[name] = index
        if duplicates:
            raise DataContractError(
                f"Encabezados duplicados en retiros 15min: {sorted(duplicates)}."
            )
        required = {
            "nombre_barra",
            "tension",
            "clave",
            "Cuarto de Hora",
            "Fecha_Medicion",
            "descripcion",
            "medida_3",
            "Zona",
            "Nombre_Corto",
        }
        missing = required - positions.keys()
        if missing:
            raise DataContractError(
                f"Faltan columnas en retiros 15min: {sorted(missing)}; observadas={list(header)}."
            )
        return cls(
            bar=positions["nombre_barra"],
            tension=positions["tension"],
            key=positions["clave"],
            quarter_month=positions["Cuarto de Hora"],
            measured_at=positions["Fecha_Medicion"],
            description=positions["descripcion"],
            energy=positions["medida_3"],
            source_zone=positions["Zona"],
            owner=positions["Nombre_Corto"],
        )


def _normalize_owner(value: str) -> str:
    return value.strip().upper()


def _parse_positive_int(value: str, *, field_name: str) -> int:
    text = value.strip()
    if not text:
        raise DataContractError(f"{field_name} está vacío.")
    try:
        parsed = int(text)
    except ValueError:
        try:
            parsed = int(float(text.replace(",", ".")))
        except ValueError as exc:
            raise DataContractError(f"{field_name} no es entero: {value!r}.") from exc
    if parsed <= 0:
        raise DataContractError(f"{field_name} debe ser mayor que cero: {parsed}.")
    return parsed


def compile_owner_plans(
    master_map: Mapping[str, Mapping[str, str]],
    factors_map: Mapping[str, float],
    *,
    factor_tolerance: DecimalLike,
) -> dict[str, OwnerAssignmentPlan]:
    """Valida una sola vez propietarios, zonas, métodos y factores."""

    output: dict[str, OwnerAssignmentPlan] = {}
    for owner_key, metadata in master_map.items():
        normalized = _normalize_owner(owner_key)
        zone = str(metadata.get("zona_licitacion", "")).strip().upper()
        method = str(metadata.get("metodo_asignacion", "")).strip()
        if zone not in {"Z2", "Z3"}:
            raise DataContractError(f"Zona contractual inválida para {owner_key!r}: {zone!r}.")
        if not method:
            raise DataContractError(f"Método de asignación vacío para {owner_key!r}.")
        if normalized not in factors_map:
            raise DataContractError(f"No existe factor de asignación para {owner_key!r}.")
        factor = validate_assignment_factor(
            str(factors_map[normalized]),
            tolerance=factor_tolerance,
        )
        output[normalized] = OwnerAssignmentPlan(
            zone=zone,
            method=method,
            factor=factor,
            factor_text=decimal_to_text(factor),
        )
    return output


def compile_interval_index(
    month_index: Mapping[int, Mapping[str, Any]],
    *,
    period: str,
) -> tuple[SerializedInterval | None, ...]:
    """Pre-serializa el calendario mensual en una tabla indexada por QH."""

    if not month_index:
        raise DataContractError("El índice operacional mensual está vacío.")
    max_quarter = max(month_index)
    output: list[SerializedInterval | None] = [None] * (max_quarter + 1)
    for quarter_month, metadata in month_index.items():
        ambiguous_raw = metadata.get("timestamp_referencia_ambigua", False)
        ambiguous = str(ambiguous_raw).strip().lower() in {
            "1",
            "true",
            "si",
            "sí",
            "yes",
        }
        item = SerializedInterval(
            period=period,
            operational_date=str(metadata["fecha_operacional"]),
            operational_hour=int(metadata["hora_operacional"]),
            quarter_hour=int(metadata["cuarto_hora"]),
            operational_month_hour=int(metadata["hora_mes_operacional"]),
            operational_interval=str(metadata["intervalo_operacional"]),
            reference_timestamp=str(metadata.get("timestamp_referencia", "") or ""),
            ambiguous_timestamp="true" if ambiguous else "false",
        )
        if quarter_month <= 0 or quarter_month >= len(output):
            raise DataContractError(f"Índice QH fuera de rango: {quarter_month}.")
        output[quarter_month] = item
    missing = [index for index in range(1, len(output)) if output[index] is None]
    if missing:
        raise DataContractError(f"El índice operacional tiene QH faltantes: {missing[:20]}.")
    return tuple(output)


def _validate_sample_row(row_values: Sequence[Any], output_fields: Sequence[str]) -> None:
    payload = dict(zip(output_fields, row_values, strict=True))
    RetiroAsignadoIntervalV2.model_validate(payload)


def _diagnostic_values(
    *,
    reason: str,
    row: Sequence[str],
    columns: InputColumns,
    detail: str,
    interval: SerializedInterval | None,
) -> tuple[Any, ...]:
    return (
        reason,
        row[columns.bar].strip(),
        row[columns.tension].strip(),
        row[columns.key].strip(),
        row[columns.quarter_month].strip(),
        row[columns.measured_at].strip(),
        "" if interval is None else interval.operational_date.replace("-", ""),
        "" if interval is None else interval.operational_month_hour,
        "" if interval is None else interval.quarter_hour,
        "" if interval is None else interval.reference_timestamp,
        "" if interval is None else interval.operational_date,
        "" if interval is None else interval.operational_hour,
        "" if interval is None else interval.operational_month_hour,
        "" if interval is None else interval.operational_interval,
        "" if interval is None else interval.reference_timestamp,
        "" if interval is None else interval.ambiguous_timestamp,
        row[columns.description].strip(),
        row[columns.energy].strip(),
        row[columns.source_zone].strip(),
        row[columns.owner].strip(),
        detail,
    )


def stream_assigned_withdrawals(
    *,
    input_path: Path,
    output_z2_tmp: Path,
    output_z3_tmp: Path,
    diagnostic_tmp: Path | None,
    output_fields: Sequence[str],
    diagnostic_fields: Sequence[str],
    owner_plans: Mapping[str, OwnerAssignmentPlan],
    interval_index: Sequence[SerializedInterval | None],
    delimiter: str,
    encoding: str,
    expected_rows: int | None = None,
    io_buffer_bytes: int = DEFAULT_IO_BUFFER_BYTES,
    batch_rows: int = DEFAULT_BATCH_ROWS,
    progress_every_rows: int = DEFAULT_PROGRESS_ROWS,
    validate_first_rows: int = DEFAULT_VALIDATE_FIRST_ROWS,
    validate_every_rows: int = DEFAULT_VALIDATE_EVERY_ROWS,
) -> StreamingResult:
    """Transforma millones de filas con memoria acotada y escritura atómica."""

    if batch_rows <= 0:
        raise ValueError("batch_rows debe ser mayor que cero.")
    if io_buffer_bytes < 64 * 1024:
        raise ValueError("io_buffer_bytes debe ser al menos 65536.")
    if progress_every_rows < 0:
        raise ValueError("progress_every_rows no puede ser negativo.")
    if validate_first_rows < 0:
        raise ValueError("validate_first_rows no puede ser negativo.")
    if validate_every_rows < 0:
        raise ValueError("validate_every_rows no puede ser negativo.")
    if expected_rows is not None and expected_rows < 0:
        raise ValueError("expected_rows no puede ser negativo.")

    output_z2_tmp.parent.mkdir(parents=True, exist_ok=True)
    output_z3_tmp.parent.mkdir(parents=True, exist_ok=True)
    if diagnostic_tmp is not None:
        diagnostic_tmp.parent.mkdir(parents=True, exist_ok=True)

    start = perf_counter()
    rows_read = 0
    rows_z2 = 0
    rows_z3 = 0
    diagnostic_rows = 0
    validated_rows = 0
    invalid_counter: Counter[str] = Counter()
    factor_counter: Counter[str] = Counter()
    quarter_counts = [0] * len(interval_index)
    observed_input = bytearray(len(interval_index))
    observed_z2 = bytearray(len(interval_index))
    observed_z3 = bytearray(len(interval_index))
    owner_stats: defaultdict[str, EntityStats] = defaultdict(EntityStats)
    zone_stats: defaultdict[str, EntityStats] = defaultdict(EntityStats)
    original_total = Decimal("0")
    assigned_z2_total = Decimal("0")
    assigned_z3_total = Decimal("0")

    last_owner_text = ""
    last_owner_plan: OwnerAssignmentPlan | None = None
    tension_cache: dict[str, int] = {}

    z2_batch: list[tuple[Any, ...]] = []
    z3_batch: list[tuple[Any, ...]] = []

    diagnostic_file: TextIO | None = None
    try:
        with (
            input_path.open(
                "r",
                encoding=csv_encoding(encoding),
                errors="strict",
                newline="",
                buffering=io_buffer_bytes,
            ) as source_file,
            output_z2_tmp.open(
                "w",
                encoding="utf-8",
                newline="",
                buffering=io_buffer_bytes,
            ) as z2_file,
            output_z3_tmp.open(
                "w",
                encoding="utf-8",
                newline="",
                buffering=io_buffer_bytes,
            ) as z3_file,
        ):
            reader = csv.reader(source_file, delimiter=delimiter)
            try:
                header = next(reader)
            except StopIteration as exc:
                raise DataContractError(f"Archivo vacío: {input_path}.") from exc
            columns = InputColumns.from_header(header)

            z2_writer = csv.writer(z2_file, delimiter=delimiter, lineterminator="\n")
            z3_writer = csv.writer(z3_file, delimiter=delimiter, lineterminator="\n")
            z2_writer.writerow(output_fields)
            z3_writer.writerow(output_fields)

            diagnostic_writer: Any | None = None
            if diagnostic_tmp is not None:
                diagnostic_file = diagnostic_tmp.open(
                    "w",
                    encoding="utf-8",
                    newline="",
                    buffering=io_buffer_bytes,
                )
                diagnostic_writer = csv.writer(
                    diagnostic_file,
                    delimiter=delimiter,
                    lineterminator="\n",
                )
                diagnostic_writer.writerow(diagnostic_fields)

            for row in reader:
                rows_read += 1
                if len(row) != len(header):
                    reason = "cantidad_columnas_invalida"
                    invalid_counter[reason] += 1
                    diagnostic_rows += 1
                    if diagnostic_writer is not None:
                        padded = list(row) + [""] * max(0, len(header) - len(row))
                        diagnostic_writer.writerow(
                            _diagnostic_values(
                                reason=reason,
                                row=padded,
                                columns=columns,
                                detail=(f"observadas={len(row)}, esperadas={len(header)}"),
                                interval=None,
                            )
                        )
                    continue

                quarter_text = row[columns.quarter_month].strip()
                try:
                    quarter_month = int(quarter_text)
                except ValueError:
                    reason = "cuarto_hora_invalido"
                    invalid_counter[reason] += 1
                    diagnostic_rows += 1
                    if diagnostic_writer is not None:
                        diagnostic_writer.writerow(
                            _diagnostic_values(
                                reason=reason,
                                row=row,
                                columns=columns,
                                detail=f"Cuarto de Hora={quarter_text!r}",
                                interval=None,
                            )
                        )
                    continue

                if quarter_month <= 0 or quarter_month >= len(interval_index):
                    reason = "intervalo_operacional_invalido"
                    invalid_counter[reason] += 1
                    diagnostic_rows += 1
                    if diagnostic_writer is not None:
                        diagnostic_writer.writerow(
                            _diagnostic_values(
                                reason=reason,
                                row=row,
                                columns=columns,
                                detail=f"QH fuera del índice: {quarter_month}",
                                interval=None,
                            )
                        )
                    continue

                interval = interval_index[quarter_month]
                if interval is None:
                    reason = "intervalo_operacional_invalido"
                    invalid_counter[reason] += 1
                    diagnostic_rows += 1
                    if diagnostic_writer is not None:
                        diagnostic_writer.writerow(
                            _diagnostic_values(
                                reason=reason,
                                row=row,
                                columns=columns,
                                detail=f"QH sin metadata operacional: {quarter_month}",
                                interval=None,
                            )
                        )
                    continue

                quarter_counts[quarter_month] += 1
                observed_input[quarter_month] = 1

                owner_text = row[columns.owner].strip()
                if owner_text != last_owner_text:
                    last_owner_text = owner_text
                    last_owner_plan = owner_plans.get(_normalize_owner(owner_text))
                plan = last_owner_plan
                if plan is None:
                    reason = (
                        "nombre_corto_vacio"
                        if not owner_text
                        else "nombre_corto_no_existe_en_maestro_o_factores"
                    )
                    invalid_counter[reason] += 1
                    diagnostic_rows += 1
                    if diagnostic_writer is not None:
                        diagnostic_writer.writerow(
                            _diagnostic_values(
                                reason=reason,
                                row=row,
                                columns=columns,
                                detail="",
                                interval=interval,
                            )
                        )
                    continue

                energy_text = row[columns.energy].strip().replace(",", ".")
                try:
                    source_energy = Decimal(energy_text)
                except InvalidOperation:
                    reason = "medida_3_no_numerica"
                    invalid_counter[reason] += 1
                    diagnostic_rows += 1
                    if diagnostic_writer is not None:
                        diagnostic_writer.writerow(
                            _diagnostic_values(
                                reason=reason,
                                row=row,
                                columns=columns,
                                detail=f"medida_3={energy_text!r}",
                                interval=interval,
                            )
                        )
                    continue

                if not source_energy.is_finite():
                    reason = "medida_3_no_finita"
                    invalid_counter[reason] += 1
                    diagnostic_rows += 1
                    if diagnostic_writer is not None:
                        diagnostic_writer.writerow(
                            _diagnostic_values(
                                reason=reason,
                                row=row,
                                columns=columns,
                                detail=f"medida_3={energy_text!r}",
                                interval=interval,
                            )
                        )
                    continue

                tension_text = row[columns.tension].strip()
                tension = tension_cache.get(tension_text)
                if tension is None:
                    try:
                        tension = _parse_positive_int(
                            tension_text,
                            field_name="tension_retiro_kv",
                        )
                    except DataContractError as exc:
                        reason = "tension_invalida"
                        invalid_counter[reason] += 1
                        diagnostic_rows += 1
                        if diagnostic_writer is not None:
                            diagnostic_writer.writerow(
                                _diagnostic_values(
                                    reason=reason,
                                    row=row,
                                    columns=columns,
                                    detail=str(exc),
                                    interval=interval,
                                )
                            )
                        continue
                    tension_cache[tension_text] = tension

                bar = row[columns.bar].strip()
                key = row[columns.key].strip()
                if not bar or not key:
                    reason = "identificador_retiro_vacio"
                    invalid_counter[reason] += 1
                    diagnostic_rows += 1
                    if diagnostic_writer is not None:
                        diagnostic_writer.writerow(
                            _diagnostic_values(
                                reason=reason,
                                row=row,
                                columns=columns,
                                detail=f"barra={bar!r}, clave={key!r}",
                                interval=interval,
                            )
                        )
                    continue

                assigned_energy = source_energy * plan.factor
                source_energy_text = decimal_to_text(source_energy)
                assigned_energy_text = decimal_to_text(assigned_energy)
                output_row = (
                    SCHEMA_VERSION,
                    ARTIFACT_TYPE,
                    *interval.csv_values(),
                    plan.zone,
                    bar,
                    tension,
                    key,
                    owner_text,
                    row[columns.description].strip(),
                    plan.method,
                    plan.factor_text,
                    source_energy_text,
                    assigned_energy_text,
                    row[columns.measured_at].strip(),
                    quarter_month,
                    row[columns.source_zone].strip(),
                )

                should_validate = validated_rows < validate_first_rows or (
                    validate_every_rows > 0 and rows_read % validate_every_rows == 0
                )
                if should_validate:
                    _validate_sample_row(output_row, output_fields)
                    validated_rows += 1

                factor_counter[plan.factor_text] += 1
                owner = owner_stats[owner_text]
                owner.rows += 1
                owner.keys.add(key)
                owner.original_energy_kwh += source_energy
                owner.assigned_energy_kwh += assigned_energy
                zone = zone_stats[plan.zone]
                zone.rows += 1
                zone.keys.add(key)
                zone.original_energy_kwh += source_energy
                zone.assigned_energy_kwh += assigned_energy
                original_total += source_energy

                if plan.zone == "Z2":
                    z2_batch.append(output_row)
                    observed_z2[quarter_month] = 1
                    rows_z2 += 1
                    assigned_z2_total += assigned_energy
                    if len(z2_batch) >= batch_rows:
                        z2_writer.writerows(z2_batch)
                        z2_batch.clear()
                else:
                    z3_batch.append(output_row)
                    observed_z3[quarter_month] = 1
                    rows_z3 += 1
                    assigned_z3_total += assigned_energy
                    if len(z3_batch) >= batch_rows:
                        z3_writer.writerows(z3_batch)
                        z3_batch.clear()

                if progress_every_rows > 0 and rows_read % progress_every_rows == 0:
                    elapsed = max(perf_counter() - start, 1e-9)
                    rate = rows_read / elapsed
                    if expected_rows and expected_rows > rows_read:
                        eta = (expected_rows - rows_read) / rate
                        progress = rows_read / expected_rows * 100
                        LOGGER.info(
                            "Progreso retiros asignados | filas=%s/%s | %.1f%% | "
                            "velocidad=%.0f filas/s | ETA=%.1f min",
                            f"{rows_read:,}",
                            f"{expected_rows:,}",
                            progress,
                            rate,
                            eta / 60,
                        )
                    else:
                        LOGGER.info(
                            "Progreso retiros asignados | filas=%s | "
                            "velocidad=%.0f filas/s | transcurrido=%.1f min",
                            f"{rows_read:,}",
                            rate,
                            elapsed / 60,
                        )

            if z2_batch:
                z2_writer.writerows(z2_batch)
            if z3_batch:
                z3_writer.writerows(z3_batch)
            z2_file.flush()
            z3_file.flush()
            os.fsync(z2_file.fileno())
            os.fsync(z3_file.fileno())
            if diagnostic_file is not None:
                diagnostic_file.flush()
                os.fsync(diagnostic_file.fileno())
    finally:
        if diagnostic_file is not None:
            diagnostic_file.close()

    elapsed = max(perf_counter() - start, 1e-9)
    return StreamingResult(
        rows_read=rows_read,
        rows_z2=rows_z2,
        rows_z3=rows_z3,
        diagnostic_rows=diagnostic_rows,
        original_energy_kwh=original_total,
        assigned_energy_z2_kwh=assigned_z2_total,
        assigned_energy_z3_kwh=assigned_z3_total,
        invalid_by_reason=dict(sorted(invalid_counter.items())),
        factor_distribution=dict(sorted(factor_counter.items())),
        quarter_counts=tuple(quarter_counts),
        observed_quarters_input=frozenset(
            index for index, present in enumerate(observed_input) if present
        ),
        observed_quarters_z2=frozenset(
            index for index, present in enumerate(observed_z2) if present
        ),
        observed_quarters_z3=frozenset(
            index for index, present in enumerate(observed_z3) if present
        ),
        owner_stats=dict(owner_stats),
        zone_stats=dict(zone_stats),
        elapsed_seconds=elapsed,
        rows_per_second=rows_read / elapsed,
        validated_sample_rows=validated_rows,
    )


__all__ = [
    "DEFAULT_BATCH_ROWS",
    "DEFAULT_IO_BUFFER_BYTES",
    "DEFAULT_PROGRESS_ROWS",
    "DEFAULT_VALIDATE_EVERY_ROWS",
    "DEFAULT_VALIDATE_FIRST_ROWS",
    "OwnerAssignmentPlan",
    "SerializedInterval",
    "StreamingResult",
    "compile_interval_index",
    "compile_owner_plans",
    "stream_assigned_withdrawals",
]
