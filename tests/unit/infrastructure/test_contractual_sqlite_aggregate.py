from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import PurchasePointContractEnergyV1
from licitacion_2025_02.domain.contractual_dimensions import AssignmentMethod, ContractBlock
from licitacion_2025_02.infrastructure.contractual_sqlite_aggregate import (
    PurchaseContractAggregator,
)


def _row(energy: str) -> PurchasePointContractEnergyV1:
    return PurchasePointContractEnergyV1(
        periodo="202606",
        fecha_operacional=date(2026, 6, 1),
        hora_operacional=1,
        cuarto_hora=1,
        hora_mes_operacional=1,
        intervalo_operacional="20260601_01_1",
        timestamp_referencia=None,
        timestamp_referencia_ambigua=False,
        zona=ZoneId.Z2,
        barra_punto_compra="P1",
        nombre_corto="SUM_EMELCA_A",
        concesionaria_id="EMELCA",
        concesionaria_nombre="EMELCA",
        distribuidora_id="EMELCA",
        grupo_balance_id="SUM_EMELCA",
        grupo_balance_fuente="SUM_EMELCA_A",
        bloque_id=ContractBlock.A,
        metodo_asignacion=AssignmentMethod.ASIGNACION_DX,
        codigo_contrato_cne="2025/02_X",
        suministrador_id="ENEL_GENERACION",
        suministrador_nombre_fuente="Enel Generación Chile",
        participacion_contractual=Decimal("0.5"),
        energia_punto_compra_kwh=Decimal(energy),
        source_rows_count=1,
    )


def test_purchase_aggregator_sums_same_contract_identity_without_float(tmp_path: Path) -> None:
    database = tmp_path / "purchase.sqlite"
    with PurchaseContractAggregator(database) as aggregator:
        aggregator.add(_row("1.1234567890124"))
        aggregator.add(_row("2.0000000000004"))
        metrics = aggregator.finish()
        rows = list(aggregator.rows())

    assert metrics.raw_route_contributions == 2
    assert metrics.aggregated_rows == 1
    assert len(rows) == 1
    assert rows[0].energia_punto_compra_kwh == Decimal("3.123456789012")
    assert rows[0].source_rows_count == 2
    assert not database.exists()
