from __future__ import annotations

from datetime import date
from decimal import Decimal

from licitacion_2025_02.application.contractual_dvc_service import DvcV2Accumulator
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import DVCContractIntervalV1
from licitacion_2025_02.domain.contractual_dimensions import AssignmentMethod, ContractBlock


def _detail(*, code: str, block: ContractBlock, energy: str, dvc: str) -> DVCContractIntervalV1:
    return DVCContractIntervalV1(
        periodo="202606",
        fecha_operacional=date(2026, 6, 1),
        hora_operacional=1,
        cuarto_hora=1,
        hora_mes_operacional=1,
        intervalo_operacional="20260601_01_1",
        timestamp_referencia="2026-06-01T00:00",
        timestamp_referencia_ambigua=False,
        zona=ZoneId.Z2,
        barra_punto_compra="P1",
        nombre_corto=f"SUM_EMELCA_{block.value}",
        concesionaria_id="EMELCA",
        concesionaria_nombre="EMELCA",
        distribuidora_id="EMELCA",
        grupo_balance_id="SUM_EMELCA",
        grupo_balance_fuente=f"SUM_EMELCA_{block.value}",
        bloque_id=block,
        metodo_asignacion=AssignmentMethod.ASIGNACION_DX,
        codigo_contrato_cne=code,
        suministrador_id="ENEL_GENERACION",
        suministrador_nombre_fuente="Enel Generación Chile",
        energia_punto_compra_kwh=Decimal(energy) * Decimal("-1000"),
        fm_punto_compra=Decimal("1"),
        fm_punto_oferta=Decimal("1"),
        factor_modulacion=Decimal("1"),
        energia_equivalente_mwh=Decimal(energy),
        mai_usd_mwh=Decimal("2"),
        dvc_usd=Decimal(dvc),
        source_rows_count=1,
        metodologia_calculo="test",
    )


def test_v2_projection_sums_only_after_contractual_dvc_valuation() -> None:
    accumulator = DvcV2Accumulator()
    accumulator.add(_detail(code="2025/02-X-A", block=ContractBlock.A, energy="1", dvc="2"))
    accumulator.add(_detail(code="2025/02-X-B", block=ContractBlock.B, energy="3", dvc="6"))

    rows = accumulator.rows()

    assert len(rows) == 1
    assert rows[0].energia_equivalente_mwh == Decimal("4")
    assert rows[0].dvc_usd == Decimal("8")
    assert rows[0].source_rows_count == 2
    assert rows[0].metodologia_calculo == "test"
