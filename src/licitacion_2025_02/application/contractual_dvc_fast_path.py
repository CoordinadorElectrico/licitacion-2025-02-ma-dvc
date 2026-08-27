"""Valorización DVC contractual posicional y paralela por zona."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from time import perf_counter

from ..domain.contract import ZoneId
from ..domain.contractual_artifacts import (
    DVCContractIntervalV1,
    PurchasePointContractEnergyV1,
)
from ..domain.errors import DataContractError
from ..domain.units import decimal_to_text
from ..infrastructure.contractual_fast_io import (
    PositionalWriteMetrics,
    open_contractual_rows,
    write_contractual_rows_atomic,
)
from ..infrastructure.csv_io import normalize_text
from ..infrastructure.process_memory import peak_rss_bytes
from .contractual_dvc_service import ContractSummaryAccumulator, DvcV2Accumulator
from .dvc_fast_path import CompiledModulation


@dataclass(slots=True)
class FastDvcMetrics:
    rows_input: int = 0
    detail_energy_equivalent_mwh: Decimal = Decimal("0")
    detail_dvc_usd: Decimal = Decimal("0")
    elapsed_seconds: float = 0.0

    @property
    def rows_per_second(self) -> float:
        if self.elapsed_seconds <= 0:
            return 0.0
        return self.rows_input / self.elapsed_seconds


def _bool_from_text(value: str) -> bool:
    normalized = value.strip().casefold()
    if normalized in {"true", "1", "yes", "si", "sí"}:
        return True
    if normalized in {"false", "0", "no", ""}:
        return False
    raise DataContractError(f"Booleano contractual inválido: {value!r}.")


def stream_contract_dvc_rows(
    *,
    purchase_path: Path,
    expected_zone: ZoneId,
    mai_by_zone_interval: Mapping[tuple[str, str], Decimal],
    modulations_by_zone_bar: Mapping[tuple[str, str], CompiledModulation],
    delimiter: str,
    encoding: str = "utf-8",
    methodology: str = "contractual_cne",
    dvc_v2_accumulator: DvcV2Accumulator,
    summary_accumulator: ContractSummaryAccumulator,
    metrics: FastDvcMetrics,
    io_buffer_bytes: int = 16 * 1024 * 1024,
    validate_first_rows: int = 32,
    validate_every_rows: int = 100_000,
    progress_every_rows: int = 100_000,
) -> Iterator[tuple[object, ...]]:
    """Valoriza un artefacto CNE con la misma aritmética Decimal canónica."""

    started = perf_counter()
    zone_value = expected_zone.value
    modulation_cache: dict[str, CompiledModulation] = {}

    with open_contractual_rows(
        purchase_path,
        PurchasePointContractEnergyV1,
        delimiter=delimiter,
        encoding=encoding,
        io_buffer_bytes=io_buffer_bytes,
        validate_first_rows=validate_first_rows,
        validate_every_rows=validate_every_rows,
    ) as (layout, rows):
        index = layout.positions
        for row in rows:
            metrics.rows_input += 1
            observed_zone = row[index["zona"]].upper()
            if observed_zone != zone_value:
                raise DataContractError(
                    f"Energía contractual fuera de zona {zone_value}: {observed_zone}."
                )

            interval = row[index["intervalo_operacional"]]
            mai = mai_by_zone_interval.get((zone_value, interval))
            if mai is None:
                raise DataContractError(
                    f"Sin MA para {zone_value}/{interval} durante valorización CNE."
                )

            purchase_point_raw = row[index["barra_punto_compra"]]
            normalized_bar = normalize_text(purchase_point_raw)
            modulation = modulation_cache.get(normalized_bar)
            if modulation is None:
                modulation = modulations_by_zone_bar.get((zone_value, normalized_bar))
                if modulation is None:
                    raise DataContractError(f"Sin modulación para {(zone_value, normalized_bar)}.")
                modulation_cache[normalized_bar] = modulation

            energy_purchase = Decimal(row[index["energia_punto_compra_kwh"]])
            energy_equivalent = energy_purchase * modulation.equivalent_energy_multiplier
            dvc = energy_equivalent * mai
            metrics.detail_energy_equivalent_mwh += energy_equivalent
            metrics.detail_dvc_usd += dvc
            ambiguous = _bool_from_text(row[index["timestamp_referencia_ambigua"]])
            source_count = int(row[index["source_rows_count"]])
            timestamp_text = row[index["timestamp_referencia"]]
            timestamp = timestamp_text or None
            hour = int(row[index["hora_operacional"]])
            quarter = int(row[index["cuarto_hora"]])
            month_hour = int(row[index["hora_mes_operacional"]])

            dvc_v2_accumulator.add_values(
                periodo=row[index["periodo"]],
                fecha_operacional=row[index["fecha_operacional"]],
                hora_operacional=hour,
                cuarto_hora=quarter,
                hora_mes_operacional=month_hour,
                intervalo_operacional=interval,
                timestamp_referencia=timestamp,
                timestamp_referencia_ambigua=ambiguous,
                zona=zone_value,
                barra_punto_compra=modulation.display_name,
                energia_punto_compra_kwh=energy_purchase,
                fm_punto_compra=modulation.purchase_factor,
                fm_punto_oferta=modulation.offer_factor,
                factor_modulacion=modulation.modulation_factor,
                energia_equivalente_mwh=energy_equivalent,
                mai_usd_mwh=mai,
                dvc_usd=dvc,
                source_rows_count=source_count,
                metodologia_calculo=methodology,
            )
            summary_accumulator.add_values(
                concesionaria_id=row[index["concesionaria_id"]],
                concesionaria_nombre=row[index["concesionaria_nombre"]],
                codigo_contrato_cne=row[index["codigo_contrato_cne"]],
                suministrador_nombre_fuente=row[index["suministrador_nombre_fuente"]],
                zona=expected_zone,
                bloque_id=row[index["bloque_id"]],
                nombre_corto=row[index["nombre_corto"]],
                energia_equivalente_mwh=energy_equivalent,
                dvc_usd=dvc,
            )

            yield (
                "1.0.0",
                "dvc_contract_interval",
                row[index["periodo"]],
                row[index["fecha_operacional"]],
                row[index["hora_operacional"]],
                row[index["cuarto_hora"]],
                row[index["hora_mes_operacional"]],
                interval,
                timestamp_text,
                row[index["timestamp_referencia_ambigua"]],
                zone_value,
                modulation.display_name,
                row[index["nombre_corto"]],
                row[index["concesionaria_id"]],
                row[index["concesionaria_nombre"]],
                row[index["distribuidora_id"]],
                row[index["grupo_balance_id"]],
                row[index["grupo_balance_fuente"]],
                row[index["bloque_id"]],
                row[index["metodo_asignacion"]],
                row[index["codigo_contrato_cne"]],
                row[index["suministrador_id"]],
                row[index["suministrador_nombre_fuente"]],
                row[index["energia_punto_compra_kwh"]],
                decimal_to_text(modulation.purchase_factor),
                decimal_to_text(modulation.offer_factor),
                decimal_to_text(modulation.modulation_factor),
                decimal_to_text(energy_equivalent),
                decimal_to_text(mai),
                decimal_to_text(dvc),
                source_count,
                methodology,
            )

            if progress_every_rows > 0 and metrics.rows_input % progress_every_rows == 0:
                elapsed = max(perf_counter() - started, 1e-9)
                print(
                    f"DVC {zone_value} · filas={metrics.rows_input:,} · "
                    f"velocidad={metrics.rows_input / elapsed:,.0f} filas/s · "
                    f"transcurrido={elapsed / 60:.1f} min",
                    flush=True,
                )

    metrics.elapsed_seconds = max(perf_counter() - started, 1e-9)


@dataclass(frozen=True, slots=True)
class ContractualDvcZoneTask:
    zone: str
    input_path: str
    detail_path: str
    delimiter: str
    encoding: str
    methodology: str
    mai_by_zone_interval: dict[tuple[str, str], Decimal]
    modulations_by_zone_bar: dict[tuple[str, str], CompiledModulation]
    progress_every_rows: int
    validate_first_rows: int
    validate_every_rows: int
    io_buffer_bytes: int
    batch_rows: int


@dataclass(frozen=True, slots=True)
class ContractualDvcZoneResult:
    zone: str
    detail_path: str
    write_metrics: PositionalWriteMetrics
    fast_metrics: FastDvcMetrics
    dvc_accumulator: DvcV2Accumulator
    summary_accumulator: ContractSummaryAccumulator
    peak_rss_bytes: int


def run_contractual_dvc_zone(
    task: ContractualDvcZoneTask,
) -> ContractualDvcZoneResult:
    """Valoriza una zona completa en un proceso independiente."""

    zone = ZoneId(task.zone)
    dvc_accumulator = DvcV2Accumulator()
    summary_accumulator = ContractSummaryAccumulator()
    fast_metrics = FastDvcMetrics()
    detail_rows = stream_contract_dvc_rows(
        purchase_path=Path(task.input_path),
        expected_zone=zone,
        mai_by_zone_interval=task.mai_by_zone_interval,
        modulations_by_zone_bar=task.modulations_by_zone_bar,
        methodology=task.methodology,
        dvc_v2_accumulator=dvc_accumulator,
        summary_accumulator=summary_accumulator,
        metrics=fast_metrics,
        delimiter=task.delimiter,
        encoding=task.encoding,
        io_buffer_bytes=task.io_buffer_bytes,
        validate_first_rows=task.validate_first_rows,
        validate_every_rows=task.validate_every_rows,
        progress_every_rows=task.progress_every_rows,
    )
    write_metrics = write_contractual_rows_atomic(
        Path(task.detail_path),
        DVCContractIntervalV1,
        detail_rows,
        delimiter=task.delimiter,
        encoding=task.encoding,
        io_buffer_bytes=task.io_buffer_bytes,
        batch_rows=task.batch_rows,
        validate_first_rows=task.validate_first_rows,
        validate_every_rows=task.validate_every_rows,
    )
    return ContractualDvcZoneResult(
        zone=task.zone,
        detail_path=task.detail_path,
        write_metrics=write_metrics,
        fast_metrics=fast_metrics,
        dvc_accumulator=dvc_accumulator,
        summary_accumulator=summary_accumulator,
        peak_rss_bytes=peak_rss_bytes(),
    )


__all__ = [
    "ContractualDvcZoneResult",
    "ContractualDvcZoneTask",
    "FastDvcMetrics",
    "run_contractual_dvc_zone",
    "stream_contract_dvc_rows",
]
