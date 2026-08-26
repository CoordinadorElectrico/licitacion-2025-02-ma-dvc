"""Agregación contractual CNE disk-backed con precisión decimal fija."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from pathlib import Path

from ..domain.contractual_artifacts import PurchasePointContractEnergyV1

ENERGY_SCALE = Decimal("1000000000000")  # 1e-12 kWh


def scaled_energy(value: Decimal) -> int:
    """Convierte kWh a entero 1e-12 kWh con redondeo determinista."""

    return int((value * ENERGY_SCALE).to_integral_value(rounding=ROUND_HALF_EVEN))


def unscaled_energy(value: int) -> Decimal:
    return Decimal(value) / ENERGY_SCALE


@dataclass(frozen=True, slots=True)
class PurchaseAggregationMetrics:
    raw_route_contributions: int
    aggregated_rows: int
    database_size_bytes: int


class PurchaseContractAggregator:
    """Agrega contribuciones ruteadas sin mantenerlas todas en memoria."""

    def __init__(self, path: Path) -> None:
        self.path = path.resolve()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.unlink(missing_ok=True)
        self.connection = sqlite3.connect(self.path)
        self.connection.execute("PRAGMA journal_mode=OFF")
        self.connection.execute("PRAGMA synchronous=OFF")
        self.connection.execute("PRAGMA temp_store=MEMORY")
        self.connection.execute("PRAGMA locking_mode=EXCLUSIVE")
        self.connection.execute(
            """
            CREATE TABLE purchase_contract (
                periodo TEXT NOT NULL,
                fecha_operacional TEXT NOT NULL,
                hora_operacional INTEGER NOT NULL,
                cuarto_hora INTEGER NOT NULL,
                hora_mes_operacional INTEGER NOT NULL,
                intervalo_operacional TEXT NOT NULL,
                timestamp_referencia TEXT NOT NULL,
                timestamp_referencia_ambigua INTEGER NOT NULL,
                zona TEXT NOT NULL,
                barra_punto_compra TEXT NOT NULL,
                nombre_corto TEXT NOT NULL,
                concesionaria_id TEXT NOT NULL,
                concesionaria_nombre TEXT NOT NULL,
                distribuidora_id TEXT NOT NULL,
                grupo_balance_id TEXT NOT NULL,
                grupo_balance_fuente TEXT NOT NULL,
                bloque_id TEXT NOT NULL,
                metodo_asignacion TEXT NOT NULL,
                codigo_contrato_cne TEXT NOT NULL,
                suministrador_id TEXT NOT NULL,
                suministrador_nombre_fuente TEXT NOT NULL,
                participacion_contractual TEXT NOT NULL,
                energia_scaled INTEGER NOT NULL,
                source_rows_count INTEGER NOT NULL,
                PRIMARY KEY (
                    intervalo_operacional,
                    zona,
                    barra_punto_compra,
                    nombre_corto,
                    concesionaria_id,
                    distribuidora_id,
                    grupo_balance_id,
                    grupo_balance_fuente,
                    bloque_id,
                    metodo_asignacion,
                    codigo_contrato_cne,
                    suministrador_id,
                    suministrador_nombre_fuente
                )
            ) WITHOUT ROWID
            """
        )
        self._raw_contributions = 0
        self.connection.execute("BEGIN")

    def add(self, row: PurchasePointContractEnergyV1) -> None:
        self.connection.execute(
            """
            INSERT INTO purchase_contract VALUES (
                ?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?
            )
            ON CONFLICT (
                intervalo_operacional,
                zona,
                barra_punto_compra,
                nombre_corto,
                concesionaria_id,
                distribuidora_id,
                grupo_balance_id,
                grupo_balance_fuente,
                bloque_id,
                metodo_asignacion,
                codigo_contrato_cne,
                suministrador_id,
                suministrador_nombre_fuente
            ) DO UPDATE SET
                energia_scaled = energia_scaled + excluded.energia_scaled,
                source_rows_count = source_rows_count + excluded.source_rows_count
            """,
            (
                row.periodo,
                row.fecha_operacional.isoformat(),
                row.hora_operacional,
                row.cuarto_hora,
                row.hora_mes_operacional,
                row.intervalo_operacional,
                row.timestamp_referencia or "",
                int(row.timestamp_referencia_ambigua),
                row.zona.value,
                row.barra_punto_compra,
                row.nombre_corto,
                row.concesionaria_id,
                row.concesionaria_nombre,
                row.distribuidora_id,
                row.grupo_balance_id,
                row.grupo_balance_fuente,
                row.bloque_id.value,
                row.metodo_asignacion.value,
                row.codigo_contrato_cne,
                row.suministrador_id,
                row.suministrador_nombre_fuente,
                str(row.participacion_contractual),
                scaled_energy(row.energia_punto_compra_kwh),
                row.source_rows_count,
            ),
        )
        self._raw_contributions += 1

    def finish(self) -> PurchaseAggregationMetrics:
        self.connection.commit()
        count_row = self.connection.execute("SELECT COUNT(*) FROM purchase_contract").fetchone()
        if count_row is None:
            raise RuntimeError("SQLite no devolvió el conteo contractual esperado.")
        rows = int(count_row[0])
        self.connection.execute("PRAGMA optimize")
        self.connection.commit()
        return PurchaseAggregationMetrics(
            raw_route_contributions=self._raw_contributions,
            aggregated_rows=rows,
            database_size_bytes=self.path.stat().st_size,
        )

    def rows(self) -> Iterator[PurchasePointContractEnergyV1]:
        cursor = self.connection.execute(
            """
            SELECT
                periodo, fecha_operacional, hora_operacional, cuarto_hora,
                hora_mes_operacional, intervalo_operacional, timestamp_referencia,
                timestamp_referencia_ambigua, zona, barra_punto_compra,
                nombre_corto, concesionaria_id, concesionaria_nombre,
                distribuidora_id, grupo_balance_id, grupo_balance_fuente,
                bloque_id, metodo_asignacion, codigo_contrato_cne,
                suministrador_id, suministrador_nombre_fuente,
                participacion_contractual, energia_scaled, source_rows_count
            FROM purchase_contract
            ORDER BY
                fecha_operacional, hora_operacional, cuarto_hora,
                zona, barra_punto_compra, concesionaria_id,
                codigo_contrato_cne, suministrador_id, bloque_id, nombre_corto
            """
        )
        for raw in cursor:
            yield PurchasePointContractEnergyV1(
                periodo=raw[0],
                fecha_operacional=raw[1],
                hora_operacional=raw[2],
                cuarto_hora=raw[3],
                hora_mes_operacional=raw[4],
                intervalo_operacional=raw[5],
                timestamp_referencia=raw[6] or None,
                timestamp_referencia_ambigua=bool(raw[7]),
                zona=raw[8],
                barra_punto_compra=raw[9],
                nombre_corto=raw[10],
                concesionaria_id=raw[11],
                concesionaria_nombre=raw[12],
                distribuidora_id=raw[13],
                grupo_balance_id=raw[14],
                grupo_balance_fuente=raw[15],
                bloque_id=raw[16],
                metodo_asignacion=raw[17],
                codigo_contrato_cne=raw[18],
                suministrador_id=raw[19],
                suministrador_nombre_fuente=raw[20],
                participacion_contractual=raw[21],
                energia_punto_compra_kwh=unscaled_energy(int(raw[22])),
                source_rows_count=raw[23],
            )

    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> PurchaseContractAggregator:
        return self

    def __exit__(self, exc_type: object, exc: object, traceback: object) -> None:
        try:
            if exc_type is not None:
                self.connection.rollback()
        finally:
            self.close()
            self.path.unlink(missing_ok=True)


__all__ = [
    "ENERGY_SCALE",
    "PurchaseAggregationMetrics",
    "PurchaseContractAggregator",
    "scaled_energy",
    "unscaled_energy",
]
