from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from licitacion_2025_02.application.contractual_dvc_fast_path import (
    FastDvcMetrics,
    stream_contract_dvc_rows,
)
from licitacion_2025_02.application.contractual_dvc_service import (
    ContractSummaryAccumulator,
    DvcV2Accumulator,
    value_contract_dvc_row,
)
from licitacion_2025_02.application.dvc_fast_path import CompiledModulation
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import (
    DVCContractIntervalV1,
    PurchasePointContractEnergyV1,
)
from licitacion_2025_02.domain.contractual_dimensions import (
    AssignmentMethod,
    ContractBlock,
)
from licitacion_2025_02.infrastructure.contractual_artifact_io import (
    iter_contractual_csv,
    write_contractual_csv_atomic,
)
from licitacion_2025_02.infrastructure.contractual_fast_io import (
    write_contractual_rows_atomic,
)


def _purchase(*, owner: str, code: str, energy: str) -> PurchasePointContractEnergyV1:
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
        barra_punto_compra="PUNTO 1",
        nombre_corto=owner,
        concesionaria_id="CGE",
        concesionaria_nombre="CGE Distribución S.A.",
        distribuidora_id="CGE_Z2",
        grupo_balance_id="SUM_CGED_Z2",
        grupo_balance_fuente=owner,
        bloque_id=ContractBlock.A,
        metodo_asignacion=AssignmentMethod.DIRECTO,
        codigo_contrato_cne=code,
        suministrador_id="ENEL_GENERACION",
        suministrador_nombre_fuente="Enel Generación Chile S.A.",
        participacion_contractual=Decimal("1"),
        energia_punto_compra_kwh=Decimal(energy),
        source_rows_count=1,
    )


def test_fast_dvc_matches_model_path_and_serialization(tmp_path: Path) -> None:
    source = tmp_path / "purchase.csv"
    destination = tmp_path / "dvc.csv"
    expected_destination = tmp_path / "dvc-expected.csv"
    rows = (
        _purchase(owner="SUM_CGED_Z2_A", code="2025/02_A", energy="1.234567890123"),
        _purchase(owner="SUM_CGED_Z2_B", code="2025/02_B", energy="-2.5"),
    )
    write_contractual_csv_atomic(source, PurchasePointContractEnergyV1, rows)

    modulation = CompiledModulation(
        display_name="PUNTO 1",
        purchase_factor=Decimal("1.1"),
        offer_factor=Decimal("1.25"),
        modulation_factor=Decimal("0.88"),
        equivalent_energy_multiplier=Decimal("-0.00088"),
    )
    mai = Decimal("13.456789012345")
    ma_map = {(ZoneId.Z2.value, "20260601_01_1"): mai}
    modulation_map = {(ZoneId.Z2.value, "PUNTO 1"): modulation}

    aggregate = DvcV2Accumulator()
    summary = ContractSummaryAccumulator()
    metrics = FastDvcMetrics()

    write_contractual_rows_atomic(
        destination,
        DVCContractIntervalV1,
        stream_contract_dvc_rows(
            purchase_path=source,
            expected_zone=ZoneId.Z2,
            mai_by_zone_interval=ma_map,
            modulations_by_zone_bar=modulation_map,
            delimiter=";",
            methodology="test_method",
            dvc_v2_accumulator=aggregate,
            summary_accumulator=summary,
            metrics=metrics,
            progress_every_rows=0,
        ),
    )

    observed = tuple(iter_contractual_csv(destination, DVCContractIntervalV1))
    expected = tuple(
        value_contract_dvc_row(
            row,
            mai_by_zone_interval=ma_map,
            modulations_by_zone_bar=modulation_map,
            methodology="test_method",
        ).model_copy(update={"timestamp_referencia": ""})
        for row in rows
    )
    write_contractual_csv_atomic(
        expected_destination,
        DVCContractIntervalV1,
        expected,
    )

    assert observed == expected
    assert destination.read_bytes() == expected_destination.read_bytes()
    assert metrics.rows_input == 2
    assert metrics.detail_energy_equivalent_mwh == sum(
        (item.energia_equivalente_mwh for item in expected), Decimal("0")
    )
    assert metrics.detail_dvc_usd == sum((item.dvc_usd for item in expected), Decimal("0"))
    assert aggregate.rows() == DvcV2Accumulator_from_rows(expected).rows()
    assert summary.rows() == ContractSummaryAccumulator_from_rows(expected).rows()


def DvcV2Accumulator_from_rows(
    rows: tuple[DVCContractIntervalV1, ...],
) -> DvcV2Accumulator:
    accumulator = DvcV2Accumulator()
    for row in rows:
        accumulator.add(row)
    return accumulator


def ContractSummaryAccumulator_from_rows(
    rows: tuple[DVCContractIntervalV1, ...],
) -> ContractSummaryAccumulator:
    accumulator = ContractSummaryAccumulator()
    for row in rows:
        accumulator.add(row)
    return accumulator
