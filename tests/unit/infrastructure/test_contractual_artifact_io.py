from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import PurchasePointContractEnergyV1
from licitacion_2025_02.domain.contractual_dimensions import AssignmentMethod, ContractBlock
from licitacion_2025_02.infrastructure.contractual_artifact_io import (
    write_contractual_csv_atomic,
)


def _row(code: str) -> PurchasePointContractEnergyV1:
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
        energia_punto_compra_kwh=Decimal("1.25"),
        source_rows_count=1,
    )


def test_contractual_writer_reports_actual_row_count(tmp_path: Path) -> None:
    path = tmp_path / "purchase.csv"
    metrics = write_contractual_csv_atomic(
        path,
        PurchasePointContractEnergyV1,
        (_row("2025/02_A"), _row("2025/02_B")),
    )

    assert metrics.rows == 2
    assert metrics.rows_per_second > 0
    assert metrics.size_bytes == path.stat().st_size
