"""Agregación densa exacta de energía contractual por intervalo e identidad."""

from __future__ import annotations

from array import array
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from ..domain.errors import DataContractError
from .contractual_sqlite_aggregate import scaled_energy, unscaled_energy

MAX_OPERATIONAL_INTERVALS = 3_200
_INT64_MIN = -(2**63)
_INT64_MAX = 2**63 - 1
_UINT32_MAX = 2**32 - 1
_EPS_SCALED_EXCLUSIVE = 1_000  # abs(energy) > 1e-9 kWh


def _scaled_text(value: int) -> str:
    """Serializa un entero 1e-12 exactamente como ``Decimal/1e12``."""

    if value == 0:
        return "0"
    sign = "-" if value < 0 else ""
    absolute = abs(value)
    whole, fraction = divmod(absolute, 1_000_000_000_000)
    if fraction == 0:
        return f"{sign}{whole}"
    return f"{sign}{whole}.{fraction:012d}".rstrip("0")


def _checked_i64_add(left: int, right: int) -> int:
    value = left + right
    if value < _INT64_MIN or value > _INT64_MAX:
        raise OverflowError(
            "La energía acumulada excede int64 a escala 1e-12 kWh; "
            "se requiere revisar la escala o la unidad de entrada."
        )
    return value


@dataclass(frozen=True, slots=True)
class DenseIntervalMeta:
    periodo: str
    fecha_operacional: str
    hora_operacional: int
    cuarto_hora: int
    hora_mes_operacional: int
    intervalo_operacional: str
    timestamp_referencia: str
    timestamp_referencia_ambigua: str

    @property
    def slot(self) -> int:
        return (self.hora_mes_operacional - 1) * 4 + self.cuarto_hora - 1


@dataclass(frozen=True, slots=True)
class DensePurchaseStatic:
    barra_punto_compra: str
    nombre_corto: str
    concesionaria_id: str
    concesionaria_nombre: str
    distribuidora_id: str
    grupo_balance_id: str
    grupo_balance_fuente: str
    bloque_id: str
    metodo_asignacion: str
    codigo_contrato_cne: str
    suministrador_id: str
    suministrador_nombre_fuente: str
    participacion_contractual: str

    @property
    def identity_key(self) -> tuple[str, ...]:
        # Igual a la PK productiva, excluyendo intervalo y zona.
        return (
            self.barra_punto_compra,
            self.nombre_corto,
            self.concesionaria_id,
            self.distribuidora_id,
            self.grupo_balance_id,
            self.grupo_balance_fuente,
            self.bloque_id,
            self.metodo_asignacion,
            self.codigo_contrato_cne,
            self.suministrador_id,
            self.suministrador_nombre_fuente,
        )

    @property
    def sort_key(self) -> tuple[str, ...]:
        # Replica el ORDER BY del backend SQLite y añade desempates estables.
        return (
            self.barra_punto_compra,
            self.concesionaria_id,
            self.codigo_contrato_cne,
            self.suministrador_id,
            self.bloque_id,
            self.nombre_corto,
            self.distribuidora_id,
            self.grupo_balance_id,
            self.grupo_balance_fuente,
            self.metodo_asignacion,
            self.suministrador_nombre_fuente,
        )


@dataclass(frozen=True, slots=True)
class DensePurchaseMetrics:
    raw_route_contributions: int
    aggregated_rows: int
    static_combinations: int
    operational_intervals: int
    purchase_points: int
    dense_energy_bytes: int
    dense_count_bytes: int
    allocated_bytes: int
    detail_energy_scaled: int
    aggregate_energy_scaled: int


class DensePurchaseContractAggregator:
    """Acumula en arrays compactos, sin claves TEXT ni upserts SQLite."""

    def __init__(
        self,
        *,
        zone: str,
        max_intervals: int = MAX_OPERATIONAL_INTERVALS,
    ) -> None:
        if max_intervals < 1:
            raise ValueError("max_intervals debe ser positivo.")
        self.zone = zone
        self.max_intervals = max_intervals
        self._intervals: list[DenseIntervalMeta | None] = [None] * max_intervals
        self._static_by_key: dict[tuple[str, ...], int] = {}
        self._static: list[DensePurchaseStatic] = []
        self._energy: list[array[int]] = []
        self._counts: list[array[int]] = []
        self._purchase_points: list[str] = []
        self._purchase_index: dict[str, int] = {}
        self._purchase_energy: list[array[int]] = []
        self._purchase_source_counts: list[array[int]] = []
        self._raw_contributions = 0
        self._detail_rows = 0
        self._detail_energy_scaled = 0

    def register_interval(self, meta: DenseIntervalMeta) -> int:
        slot = meta.slot
        if slot < 0 or slot >= self.max_intervals:
            raise DataContractError(
                f"Intervalo fuera de capacidad: {meta.intervalo_operacional}; slot={slot}."
            )
        current = self._intervals[slot]
        if current is None:
            self._intervals[slot] = meta
        elif current != meta:
            raise DataContractError(
                f"Metadata operacional inconsistente para slot={slot}: {current} != {meta}."
            )
        return slot

    def _combo_id(self, static: DensePurchaseStatic) -> int:
        key = static.identity_key
        combo_id = self._static_by_key.get(key)
        if combo_id is not None:
            current = self._static[combo_id]
            if (
                current.concesionaria_nombre != static.concesionaria_nombre
                or current.participacion_contractual != static.participacion_contractual
            ):
                raise DataContractError(
                    f"Una identidad contractual recibió metadata estática incompatible: {key}."
                )
            return combo_id

        combo_id = len(self._static)
        self._static_by_key[key] = combo_id
        self._static.append(static)
        self._energy.append(array("q", [0]) * self.max_intervals)
        self._counts.append(array("I", [0]) * self.max_intervals)
        return combo_id

    def compile_destination(self, static: DensePurchaseStatic) -> tuple[int, int]:
        """Compila IDs enteros para una combinación estática y punto de compra."""

        combo_id = self._combo_id(static)
        purchase_id = self._purchase_index.get(static.barra_punto_compra)
        if purchase_id is None:
            purchase_id = len(self._purchase_points)
            self._purchase_index[static.barra_punto_compra] = purchase_id
            self._purchase_points.append(static.barra_punto_compra)
            self._purchase_energy.append(array("q", [0]) * self.max_intervals)
            self._purchase_source_counts.append(array("I", [0]) * self.max_intervals)
        return combo_id, purchase_id

    def add_scaled_contribution(
        self,
        *,
        interval_slot: int,
        combo_id: int,
        purchase_id: int,
        scaled: int,
        first_contract_for_source: bool,
    ) -> None:
        energies = self._energy[combo_id]
        counts = self._counts[combo_id]
        if counts[interval_slot] == 0:
            self._detail_rows += 1
        energies[interval_slot] = _checked_i64_add(int(energies[interval_slot]), scaled)
        if counts[interval_slot] >= _UINT32_MAX:
            raise OverflowError("source_rows_count excede uint32.")
        counts[interval_slot] += 1
        self._detail_energy_scaled += scaled
        self._raw_contributions += 1

        point_energy = self._purchase_energy[purchase_id]
        point_energy[interval_slot] = _checked_i64_add(
            int(point_energy[interval_slot]),
            scaled,
        )
        if first_contract_for_source:
            point_counts = self._purchase_source_counts[purchase_id]
            if point_counts[interval_slot] >= _UINT32_MAX:
                raise OverflowError("source_rows_count agregado excede uint32.")
            point_counts[interval_slot] += 1

    def add_contribution(
        self,
        *,
        interval_slot: int,
        static: DensePurchaseStatic,
        energy: Decimal,
        first_contract_for_source: bool,
    ) -> None:
        combo_id, purchase_id = self.compile_destination(static)
        self.add_scaled_contribution(
            interval_slot=interval_slot,
            combo_id=combo_id,
            purchase_id=purchase_id,
            scaled=scaled_energy(energy),
            first_contract_for_source=first_contract_for_source,
        )

    def observed_slots(self) -> tuple[int, ...]:
        return tuple(index for index, meta in enumerate(self._intervals) if meta is not None)

    def iter_detail_rows(self) -> Any:
        sorted_combo_ids = sorted(
            range(len(self._static)),
            key=lambda combo_id: self._static[combo_id].sort_key,
        )
        for slot in self.observed_slots():
            meta = self._intervals[slot]
            if meta is None:
                raise DataContractError("Intervalo observado sin metadata interna.")
            for combo_id in sorted_combo_ids:
                count = int(self._counts[combo_id][slot])
                if count == 0:
                    continue
                static = self._static[combo_id]
                yield (
                    "1.0.0",
                    "purchase_point_contract_energy_interval",
                    meta.periodo,
                    meta.fecha_operacional,
                    meta.hora_operacional,
                    meta.cuarto_hora,
                    meta.hora_mes_operacional,
                    meta.intervalo_operacional,
                    meta.timestamp_referencia,
                    meta.timestamp_referencia_ambigua,
                    self.zone,
                    static.barra_punto_compra,
                    static.nombre_corto,
                    static.concesionaria_id,
                    static.concesionaria_nombre,
                    static.distribuidora_id,
                    static.grupo_balance_id,
                    static.grupo_balance_fuente,
                    static.bloque_id,
                    static.metodo_asignacion,
                    static.codigo_contrato_cne,
                    static.suministrador_id,
                    static.suministrador_nombre_fuente,
                    static.participacion_contractual,
                    _scaled_text(int(self._energy[combo_id][slot])),
                    count,
                )

    def active_purchase_ids(self) -> tuple[int, ...]:
        """Replica el filtro histórico: algún intervalo supera 1e-9 kWh."""

        slots = self.observed_slots()
        return tuple(
            purchase_id
            for purchase_id, energies in enumerate(self._purchase_energy)
            if any(abs(int(energies[slot])) > _EPS_SCALED_EXCLUSIVE for slot in slots)
        )

    def iter_aggregate_rows(self) -> Any:
        slots = self.observed_slots()
        for purchase_id in sorted(
            self.active_purchase_ids(),
            key=self._purchase_points.__getitem__,
        ):
            purchase_point = self._purchase_points[purchase_id]
            energies = self._purchase_energy[purchase_id]
            counts = self._purchase_source_counts[purchase_id]
            for slot in slots:
                meta = self._intervals[slot]
                if meta is None:
                    raise DataContractError("Intervalo observado sin metadata interna.")
                yield (
                    "2.0.0",
                    "purchase_point_energy_interval",
                    meta.periodo,
                    meta.fecha_operacional,
                    meta.hora_operacional,
                    meta.cuarto_hora,
                    meta.hora_mes_operacional,
                    meta.intervalo_operacional,
                    meta.timestamp_referencia,
                    meta.timestamp_referencia_ambigua,
                    self.zone,
                    purchase_point,
                    f"{unscaled_energy(int(energies[slot])):.12f}",
                    int(counts[slot]),
                )

    def aggregate_energy_scaled(self) -> int:
        return sum(int(value) for values in self._purchase_energy for value in values)

    def metrics(self) -> DensePurchaseMetrics:
        energy_bytes = sum(len(values) * values.itemsize for values in self._energy) + sum(
            len(values) * values.itemsize for values in self._purchase_energy
        )
        count_bytes = sum(len(values) * values.itemsize for values in self._counts) + sum(
            len(values) * values.itemsize for values in self._purchase_source_counts
        )
        return DensePurchaseMetrics(
            raw_route_contributions=self._raw_contributions,
            aggregated_rows=self._detail_rows,
            static_combinations=len(self._static),
            operational_intervals=len(self.observed_slots()),
            purchase_points=len(self.active_purchase_ids()),
            dense_energy_bytes=energy_bytes,
            dense_count_bytes=count_bytes,
            allocated_bytes=energy_bytes + count_bytes,
            detail_energy_scaled=self._detail_energy_scaled,
            aggregate_energy_scaled=self.aggregate_energy_scaled(),
        )


__all__ = [
    "MAX_OPERATIONAL_INTERVALS",
    "DenseIntervalMeta",
    "DensePurchaseContractAggregator",
    "DensePurchaseMetrics",
    "DensePurchaseStatic",
]
