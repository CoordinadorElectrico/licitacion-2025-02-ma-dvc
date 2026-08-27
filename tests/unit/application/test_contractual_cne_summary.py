from __future__ import annotations

from datetime import date
from decimal import Decimal

from licitacion_2025_02.application.contractual_dvc_service import build_contract_summary
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import DVCContractIntervalV1
from licitacion_2025_02.domain.contractual_dimensions import AssignmentMethod, ContractBlock


def _row(block: ContractBlock, energy: str, dvc: str) -> DVCContractIntervalV1:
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
        codigo_contrato_cne="2025/02_X",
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


def test_summary_sums_blocks_only_after_interval_valuation() -> None:
    rows = (
        _row(ContractBlock.A, "1", "2"),
        _row(ContractBlock.B, "3", "6"),
        _row(ContractBlock.C, "5", "10"),
    )
    summary = build_contract_summary(rows)
    assert len(summary) == 1
    assert summary[0]["energia_equivalente_total_mwh"] == "9"
    assert summary[0]["dvc_total_usd"] == "18"
    assert summary[0]["bloques_incluidos"] == "A,B,C"
