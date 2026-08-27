from __future__ import annotations

from decimal import Decimal

from licitacion_2025_02.domain.artifacts import EnergiaPuntoCompraIntervalV2
from licitacion_2025_02.domain.contractual_artifacts import PurchasePointContractEnergyV1
from licitacion_2025_02.infrastructure.contractual_dense_aggregate import (
    DenseIntervalMeta,
    DensePurchaseContractAggregator,
    DensePurchaseStatic,
)


def _meta(quarter: int) -> DenseIntervalMeta:
    return DenseIntervalMeta(
        periodo="202601",
        fecha_operacional="2026-01-01",
        hora_operacional=1,
        cuarto_hora=quarter,
        hora_mes_operacional=1,
        intervalo_operacional=f"20260101_01_{quarter}",
        timestamp_referencia=f"2026-01-01T00:{(quarter - 1) * 15:02d}",
        timestamp_referencia_ambigua="false",
    )


def _static(code: str, owner: str) -> DensePurchaseStatic:
    return DensePurchaseStatic(
        barra_punto_compra="PUNTO_COMPRA",
        nombre_corto=owner,
        concesionaria_id="CGE",
        concesionaria_nombre="CGE Distribución S.A.",
        distribuidora_id="CGE_Z2",
        grupo_balance_id="SUM_TEST",
        grupo_balance_fuente=owner,
        bloque_id="A",
        metodo_asignacion="DIRECTO",
        codigo_contrato_cne=code,
        suministrador_id="ENEL_GENERACION",
        suministrador_nombre_fuente="Enel Generación Chile S.A.",
        participacion_contractual="1",
    )


def test_dense_aggregator_preserves_identity_order_and_exact_totals() -> None:
    aggregator = DensePurchaseContractAggregator(zone="Z2")
    slot_1 = aggregator.register_interval(_meta(1))
    slot_2 = aggregator.register_interval(_meta(2))
    aggregator.add_contribution(
        interval_slot=slot_1,
        static=_static("2025/02-B", "SUM_TEST_B"),
        energy=Decimal("1.0000000000004"),
        first_contract_for_source=False,
    )
    aggregator.add_contribution(
        interval_slot=slot_1,
        static=_static("2025/02-A", "SUM_TEST_A"),
        energy=Decimal("2.0000000000005"),
        first_contract_for_source=True,
    )
    aggregator.add_contribution(
        interval_slot=slot_2,
        static=_static("2025/02-A", "SUM_TEST_A"),
        energy=Decimal("3"),
        first_contract_for_source=True,
    )

    detail = list(aggregator.iter_detail_rows())
    assert len(detail) == 3
    detail_models = [
        PurchasePointContractEnergyV1.model_validate(
            dict(zip(PurchasePointContractEnergyV1.csv_fields(), row, strict=True))
        )
        for row in detail
    ]
    assert [item.codigo_contrato_cne for item in detail_models[:2]] == [
        "2025/02-A",
        "2025/02-B",
    ]
    # ROUND_HALF_EVEN por contribución a 1e-12 kWh.
    assert detail_models[0].energia_punto_compra_kwh == Decimal("2")
    assert detail_models[1].energia_punto_compra_kwh == Decimal("1")

    aggregate = list(aggregator.iter_aggregate_rows())
    aggregate_models = [
        EnergiaPuntoCompraIntervalV2.model_validate(
            dict(zip(EnergiaPuntoCompraIntervalV2.csv_fields(), row, strict=True))
        )
        for row in aggregate
    ]
    assert [item.energia_punto_compra_kwh for item in aggregate_models] == [
        Decimal("3"),
        Decimal("3"),
    ]
    assert aggregator.metrics().raw_route_contributions == 3
    assert aggregator.metrics().aggregated_rows == 3
