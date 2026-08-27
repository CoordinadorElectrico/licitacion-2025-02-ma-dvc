from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from datetime import date
from decimal import Decimal
from multiprocessing import get_context
from pathlib import Path

from licitacion_2025_02.application.contractual_dvc_fast_path import (
    ContractualDvcZoneTask,
    run_contractual_dvc_zone,
)
from licitacion_2025_02.application.dvc_fast_path import CompiledModulation
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import (
    DVCContractIntervalV1,
    PurchasePointContractEnergyV1,
)
from licitacion_2025_02.domain.contractual_dimensions import AssignmentMethod, ContractBlock
from licitacion_2025_02.infrastructure.contractual_artifact_io import (
    iter_contractual_csv,
    write_contractual_csv_atomic,
)


def _row(zone: ZoneId) -> PurchasePointContractEnergyV1:
    return PurchasePointContractEnergyV1(
        periodo="202606",
        fecha_operacional=date(2026, 6, 1),
        hora_operacional=1,
        cuarto_hora=1,
        hora_mes_operacional=1,
        intervalo_operacional="20260601_01_1",
        timestamp_referencia=None,
        timestamp_referencia_ambigua=False,
        zona=zone,
        barra_punto_compra="P1",
        nombre_corto=f"SUM_X_{zone.value[-1]}",
        concesionaria_id="DX",
        concesionaria_nombre="Distribuidora X",
        distribuidora_id="DX",
        grupo_balance_id="SUM_X",
        grupo_balance_fuente=f"SUM_X_{zone.value[-1]}",
        bloque_id=ContractBlock.A,
        metodo_asignacion=AssignmentMethod.ASIGNACION_DX,
        codigo_contrato_cne=f"2025/02_{zone.value}",
        suministrador_id="SUP",
        suministrador_nombre_fuente="Supplier",
        participacion_contractual=Decimal("1"),
        energia_punto_compra_kwh=Decimal("100"),
        source_rows_count=1,
    )


def test_zone_worker_is_spawn_safe_and_preserves_zone(tmp_path: Path) -> None:
    tasks: list[ContractualDvcZoneTask] = []
    multiplier = CompiledModulation(
        display_name="P1",
        purchase_factor=Decimal("1"),
        offer_factor=Decimal("2"),
        modulation_factor=Decimal("0.5"),
        equivalent_energy_multiplier=Decimal("-0.0005"),
    )
    for zone in (ZoneId.Z2, ZoneId.Z3):
        source = tmp_path / f"{zone.value}.csv"
        output = tmp_path / f"{zone.value}.out.csv"
        write_contractual_csv_atomic(source, PurchasePointContractEnergyV1, [_row(zone)])
        tasks.append(
            ContractualDvcZoneTask(
                zone=zone.value,
                input_path=str(source),
                detail_path=str(output),
                delimiter=";",
                encoding="utf-8",
                methodology="test",
                mai_by_zone_interval={(zone.value, "20260601_01_1"): Decimal("10")},
                modulations_by_zone_bar={(zone.value, "P1"): multiplier},
                progress_every_rows=0,
                validate_first_rows=1,
                validate_every_rows=0,
                io_buffer_bytes=65536,
                batch_rows=16,
            )
        )

    with ProcessPoolExecutor(max_workers=2, mp_context=get_context("spawn")) as executor:
        results = list(executor.map(run_contractual_dvc_zone, tasks))

    assert {result.zone for result in results} == {"Z2", "Z3"}
    for result in results:
        rows = list(
            iter_contractual_csv(
                Path(result.detail_path),
                DVCContractIntervalV1,
            )
        )
        assert len(rows) == 1
        assert rows[0].zona.value == result.zone
        assert rows[0].dvc_usd == Decimal("-0.5")
