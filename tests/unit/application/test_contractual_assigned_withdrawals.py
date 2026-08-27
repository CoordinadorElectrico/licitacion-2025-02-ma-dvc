from __future__ import annotations

from datetime import date
from decimal import Decimal

from licitacion_2025_02.application.contractual_dvc_service import (
    split_assigned_withdrawals,
)
from licitacion_2025_02.domain.artifacts import RetiroAsignadoIntervalV2
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import ContractPortionV1
from licitacion_2025_02.domain.contractual_dimensions import (
    AssignmentMethod,
    ContractBlock,
)


def _portion(code: str, share: str) -> ContractPortionV1:
    return ContractPortionV1(
        periodo="202606",
        nombre_corto="SUM_EMELCA_A",
        concesionaria_id="EMELCA",
        concesionaria_nombre="EMELCA",
        distribuidora_id="EMELCA",
        grupo_balance_id="SUM_EMELCA",
        grupo_balance_fuente="SUM_EMELCA_A",
        zona=ZoneId.Z2,
        bloque_id=ContractBlock.A,
        metodo_asignacion=AssignmentMethod.ASIGNACION_DX,
        codigo_contrato_cne=code,
        suministrador_id="ENEL_GENERACION",
        suministrador_nombre_fuente="Enel Generación Chile",
        energia_codigo_fuente_kwh=Decimal("1"),
        energia_licitacion_grupo_kwh=Decimal("2"),
        energia_total_grupo_kwh=Decimal("4"),
        participacion_dentro_licitacion=Decimal(share),
        factor_asignacion_agregado=Decimal("0.5"),
        factor_sobre_retiro_original=Decimal(share) * Decimal("0.5"),
        source_rows_count=1,
    )


def test_split_assigned_withdrawal_preserves_exact_total_and_identity() -> None:
    aggregate = RetiroAsignadoIntervalV2(
        periodo="202606",
        fecha_operacional=date(2026, 6, 1),
        hora_operacional=1,
        cuarto_hora=1,
        hora_mes_operacional=1,
        intervalo_operacional="20260601_01_1",
        timestamp_referencia="2026-06-01T00:00",
        timestamp_referencia_ambigua=False,
        zona=ZoneId.Z2,
        nombre_barra_retiro="BARRA",
        tension_retiro_kv=23,
        clave="CLAVE",
        nombre_corto="SUM_EMELCA_A",
        descripcion="demo",
        metodo_asignacion="ASIGNACION_DX",
        factor_asignacion=Decimal("0.5"),
        energia_retiro_original_kwh=Decimal("20"),
        energia_asignada_kwh=Decimal("10"),
    )
    detail = split_assigned_withdrawals(
        (aggregate,),
        (
            _portion("2025/02-A", "0.333333333333333333"),
            _portion("2025/02-B", "0.666666666666666667"),
        ),
    )
    assert {row.codigo_contrato_cne for row in detail} == {"2025/02-A", "2025/02-B"}
    assert sum((row.energia_asignada_contractual_kwh for row in detail), Decimal("0")) == Decimal(
        "10"
    )
    assert all(row.suministrador_id == "ENEL_GENERACION" for row in detail)
