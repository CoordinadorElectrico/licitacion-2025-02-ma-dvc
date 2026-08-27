from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from licitacion_2025_02.application.contractual_dvc_service import (
    split_assigned_withdrawals,
)
from licitacion_2025_02.application.contractual_split_fast_path import (
    FastSplitMetrics,
    compile_portions,
    stream_assigned_contract_rows,
)
from licitacion_2025_02.domain.artifacts import RetiroAsignadoIntervalV2
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import (
    AssignedWithdrawalContractV1,
    ContractPortionV1,
)
from licitacion_2025_02.domain.contractual_dimensions import AssignmentMethod, ContractBlock
from licitacion_2025_02.infrastructure.artifact_io import write_artifact_csv


def _portion(code: str, participation: str) -> ContractPortionV1:
    share = Decimal(participation)
    return ContractPortionV1(
        periodo="202601",
        nombre_corto="SUM_TEST_A",
        concesionaria_id="CGE",
        concesionaria_nombre="CGE Distribución S.A.",
        distribuidora_id="CGE_Z2",
        grupo_balance_id="SUM_TEST",
        grupo_balance_fuente="SUM_TEST_A",
        zona=ZoneId.Z2,
        bloque_id=ContractBlock.A,
        metodo_asignacion=AssignmentMethod.ASIGNACION_DX,
        codigo_contrato_cne=code,
        suministrador_id="ENEL_GENERACION",
        suministrador_nombre_fuente="Enel Generación Chile S.A.",
        energia_codigo_fuente_kwh=share * Decimal("100"),
        energia_licitacion_grupo_kwh=Decimal("100"),
        energia_total_grupo_kwh=Decimal("200"),
        participacion_dentro_licitacion=share,
        factor_asignacion_agregado=Decimal("0.5"),
        factor_sobre_retiro_original=share * Decimal("0.5"),
        source_rows_count=1,
    )


def test_fast_split_matches_domain_projection(tmp_path: Path) -> None:
    aggregate = RetiroAsignadoIntervalV2(
        periodo="202601",
        fecha_operacional=date(2026, 1, 1),
        hora_operacional=1,
        cuarto_hora=1,
        hora_mes_operacional=1,
        intervalo_operacional="20260101_01_1",
        timestamp_referencia="2026-01-01T00:00",
        timestamp_referencia_ambigua=False,
        zona=ZoneId.Z2,
        nombre_barra_retiro="BARRA",
        tension_retiro_kv=23,
        clave="CLAVE",
        nombre_corto="SUM_TEST_A",
        descripcion="Retiro",
        metodo_asignacion="ASIGNACION_DX",
        factor_asignacion=Decimal("0.5"),
        energia_retiro_original_kwh=Decimal("20.000000000002"),
        energia_asignada_kwh=Decimal("10.000000000001"),
        fecha_medicion_origen="2026-01-01 00:00:00",
        cuarto_hora_mes_origen=1,
        zona_balance_origen="NORTE",
    )
    path = tmp_path / "aggregate.csv"
    write_artifact_csv(path, RetiroAsignadoIntervalV2, (aggregate,))
    portions = (_portion("2025/02-A", "0.3"), _portion("2025/02-B", "0.7"))
    expected = split_assigned_withdrawals((aggregate,), portions)

    metrics = FastSplitMetrics()
    rows = list(
        stream_assigned_contract_rows(
            aggregate_path=path,
            portions=compile_portions(portions),
            expected_zone=ZoneId.Z2,
            delimiter=";",
            metrics=metrics,
        )
    )
    observed = tuple(
        AssignedWithdrawalContractV1.model_validate(
            dict(zip(AssignedWithdrawalContractV1.csv_fields(), row, strict=True))
        )
        for row in rows
    )
    assert observed == expected
    assert metrics.aggregate_energy_kwh == metrics.contractual_energy_kwh
