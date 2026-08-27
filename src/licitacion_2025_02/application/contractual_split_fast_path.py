"""Separación contractual posicional de retiros asignados agregados."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from time import perf_counter

from ..domain.artifacts import RetiroAsignadoIntervalV2
from ..domain.contract import ZoneId
from ..domain.contractual_artifacts import ContractPortionV1
from ..domain.errors import DataContractError
from ..domain.units import decimal_to_text
from ..infrastructure.artifact_io import iter_artifact_rows_positional


@dataclass(slots=True)
class FastSplitMetrics:
    rows_input_aggregate: int = 0
    rows_output_contractual: int = 0
    aggregate_energy_kwh: Decimal = Decimal("0")
    contractual_energy_kwh: Decimal = Decimal("0")
    elapsed_seconds: float = 0.0

    @property
    def rows_per_second(self) -> float:
        if self.elapsed_seconds <= 0:
            return 0.0
        return self.rows_input_aggregate / self.elapsed_seconds


def compile_portions(
    portions: Iterable[ContractPortionV1],
) -> dict[str, tuple[ContractPortionV1, ...]]:
    by_owner: defaultdict[str, list[ContractPortionV1]] = defaultdict(list)
    for portion in portions:
        by_owner[portion.nombre_corto].append(portion)
    return {
        owner: tuple(
            sorted(
                rows,
                key=lambda item: (
                    item.codigo_contrato_cne,
                    item.suministrador_id,
                ),
            )
        )
        for owner, rows in by_owner.items()
    }


def stream_assigned_contract_rows(
    *,
    aggregate_path: Path,
    portions: dict[str, tuple[ContractPortionV1, ...]],
    expected_zone: ZoneId,
    delimiter: str,
    metrics: FastSplitMetrics,
    progress_every_rows: int = 250_000,
) -> Iterator[tuple[object, ...]]:
    fields = tuple(RetiroAsignadoIntervalV2.csv_fields())
    index = {name: position for position, name in enumerate(fields)}
    started = perf_counter()

    for source_row in iter_artifact_rows_positional(
        aggregate_path,
        RetiroAsignadoIntervalV2,
        delimiter=delimiter,
        validate_first_rows=32,
        validate_every_rows=250_000,
    ):
        metrics.rows_input_aggregate += 1
        zone = str(source_row[index["zona"]]).upper()
        if zone != expected_zone.value:
            raise DataContractError(f"Retiro agregado fuera de zona {expected_zone.value}: {zone}.")
        owner = str(source_row[index["nombre_corto"]])
        owner_parts = portions.get(owner)
        if not owner_parts:
            raise DataContractError(f"Sin porciones contractuales para {owner}.")

        aggregate_energy = Decimal(str(source_row[index["energia_asignada_kwh"]]))
        metrics.aggregate_energy_kwh += aggregate_energy
        running = Decimal("0")
        for position, portion in enumerate(owner_parts):
            if position == len(owner_parts) - 1:
                detailed_energy = aggregate_energy - running
            else:
                detailed_energy = aggregate_energy * portion.participacion_dentro_licitacion
                running += detailed_energy
            metrics.contractual_energy_kwh += detailed_energy
            metrics.rows_output_contractual += 1
            yield (
                "1.0.0",
                "assigned_withdrawal_contract_interval",
                source_row[index["periodo"]],
                source_row[index["fecha_operacional"]],
                source_row[index["hora_operacional"]],
                source_row[index["cuarto_hora"]],
                source_row[index["hora_mes_operacional"]],
                source_row[index["intervalo_operacional"]],
                source_row[index["timestamp_referencia"]],
                source_row[index["timestamp_referencia_ambigua"]],
                zone,
                source_row[index["nombre_barra_retiro"]],
                source_row[index["tension_retiro_kv"]],
                source_row[index["clave"]],
                owner,
                source_row[index["descripcion"]],
                source_row[index["metodo_asignacion"]],
                source_row[index["factor_asignacion"]],
                decimal_to_text(portion.participacion_dentro_licitacion),
                decimal_to_text(portion.factor_sobre_retiro_original),
                source_row[index["energia_retiro_original_kwh"]],
                source_row[index["energia_asignada_kwh"]],
                decimal_to_text(detailed_energy),
                portion.concesionaria_id,
                portion.concesionaria_nombre,
                portion.distribuidora_id,
                portion.grupo_balance_id,
                portion.grupo_balance_fuente,
                portion.bloque_id.value,
                portion.codigo_contrato_cne,
                portion.suministrador_id,
                portion.suministrador_nombre_fuente,
            )

        if progress_every_rows > 0 and metrics.rows_input_aggregate % progress_every_rows == 0:
            elapsed = max(perf_counter() - started, 1e-9)
            print(
                f"{expected_zone.value} · retiros agregados={metrics.rows_input_aggregate:,} "
                f"· velocidad={metrics.rows_input_aggregate / elapsed:,.0f} filas/s",
                flush=True,
            )

    metrics.elapsed_seconds = max(perf_counter() - started, 1e-9)
    if metrics.aggregate_energy_kwh != metrics.contractual_energy_kwh:
        raise DataContractError(
            f"Separación contractual no conserva energía {expected_zone.value}: "
            f"agregado={metrics.aggregate_energy_kwh}, "
            f"detalle={metrics.contractual_energy_kwh}."
        )


__all__ = [
    "FastSplitMetrics",
    "compile_portions",
    "stream_assigned_contract_rows",
]
