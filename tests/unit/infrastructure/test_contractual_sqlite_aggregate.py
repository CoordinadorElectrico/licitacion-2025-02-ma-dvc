from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import (
    AssignedWithdrawalContractV1,
    PurchasePointContractEnergyV1,
)
from licitacion_2025_02.domain.contractual_dimensions import AssignmentMethod, ContractBlock
from licitacion_2025_02.infrastructure.contractual_sqlite_aggregate import (
    PurchaseContractAggregator,
)


def _row(energy: str, *, code: str = "2025/02_X") -> PurchasePointContractEnergyV1:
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
        codigo_contrato_cne=code,
        suministrador_id="ENEL_GENERACION",
        suministrador_nombre_fuente="Enel Generación Chile",
        participacion_contractual=Decimal("0.5"),
        energia_punto_compra_kwh=Decimal(energy),
        source_rows_count=1,
    )


def test_purchase_aggregator_sums_same_contract_identity_without_float(tmp_path: Path) -> None:
    database = tmp_path / "purchase.sqlite"
    with PurchaseContractAggregator(database, batch_size=1) as aggregator:
        aggregator.add(_row("1.1234567890124"))
        aggregator.add(_row("2.0000000000004"))
        metrics = aggregator.finish()
        rows = list(aggregator.rows())

    assert metrics.raw_route_contributions == 2
    assert metrics.aggregated_rows == 1
    assert metrics.sqlite_batches == 2
    assert metrics.sqlite_rows_submitted == 2
    assert metrics.max_buffered_keys == 1
    assert metrics.batch_size == 1
    assert len(rows) == 1
    assert rows[0].energia_punto_compra_kwh == Decimal("3.123456789012")
    assert rows[0].source_rows_count == 2
    assert not database.exists()


def test_purchase_aggregator_batches_duplicate_keys_without_changing_rounding(
    tmp_path: Path,
) -> None:
    database = tmp_path / "purchase-batched.sqlite"
    with PurchaseContractAggregator(database, batch_size=2) as aggregator:
        aggregator.add(_row("1.1234567890124"))
        aggregator.add(_row("5", code="2025/02_Y"))
        aggregator.add(_row("2.0000000000004"))
        aggregator.add(_row("3.0000000000004"))
        metrics = aggregator.finish()
        rows = {row.codigo_contrato_cne: row for row in aggregator.rows()}

    assert metrics.raw_route_contributions == 4
    assert metrics.aggregated_rows == 2
    assert metrics.sqlite_batches == 2
    assert metrics.sqlite_rows_submitted == 3
    assert rows["2025/02_X"].energia_punto_compra_kwh == Decimal("6.123456789012")
    assert rows["2025/02_X"].source_rows_count == 3
    assert rows["2025/02_Y"].energia_punto_compra_kwh == Decimal("5")


def test_add_routed_matches_original_model_path(tmp_path: Path) -> None:
    assigned = AssignedWithdrawalContractV1(
        periodo="202606",
        fecha_operacional=date(2026, 6, 1),
        hora_operacional=1,
        cuarto_hora=1,
        hora_mes_operacional=1,
        intervalo_operacional="20260601_01_1",
        timestamp_referencia=None,
        timestamp_referencia_ambigua=False,
        zona=ZoneId.Z2,
        nombre_barra_retiro="BARRA",
        tension_retiro_kv=23,
        clave="CLAVE",
        nombre_corto="SUM_EMELCA_A",
        descripcion="Retiro",
        metodo_asignacion=AssignmentMethod.ASIGNACION_DX,
        factor_asignacion_agregado=Decimal("0.5"),
        participacion_contractual=Decimal("0.5"),
        factor_contractual_sobre_retiro=Decimal("0.25"),
        energia_retiro_original_kwh=Decimal("100"),
        energia_asignada_agregada_kwh=Decimal("50"),
        energia_asignada_contractual_kwh=Decimal("25"),
        concesionaria_id="EMELCA",
        concesionaria_nombre="EMELCA",
        distribuidora_id="EMELCA",
        grupo_balance_id="SUM_EMELCA",
        grupo_balance_fuente="SUM_EMELCA_A",
        bloque_id=ContractBlock.A,
        codigo_contrato_cne="2025/02_X",
        suministrador_id="ENEL_GENERACION",
        suministrador_nombre_fuente="Enel Generación Chile",
    )
    energy = Decimal("1.1234567890124")

    with PurchaseContractAggregator(tmp_path / "model.sqlite") as model_aggregator:
        model_aggregator.add(_row(str(energy)))
        model_aggregator.finish()
        model_row = next(model_aggregator.rows())

    with PurchaseContractAggregator(tmp_path / "routed.sqlite") as routed_aggregator:
        routed_aggregator.add_routed(
            assigned,
            purchase_point="P1",
            energy=energy,
        )
        routed_aggregator.finish()
        routed_row = next(routed_aggregator.rows())

    assert routed_row == model_row
