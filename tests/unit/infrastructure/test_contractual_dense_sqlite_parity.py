from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import (
    AssignedWithdrawalContractV1,
    PurchasePointContractEnergyV1,
)
from licitacion_2025_02.domain.contractual_dimensions import (
    AssignmentMethod,
    ContractBlock,
)
from licitacion_2025_02.infrastructure.contractual_artifact_io import (
    write_contractual_csv_atomic,
)
from licitacion_2025_02.infrastructure.contractual_dense_aggregate import (
    DenseIntervalMeta,
    DensePurchaseContractAggregator,
    DensePurchaseStatic,
)
from licitacion_2025_02.infrastructure.contractual_sqlite_aggregate import (
    PurchaseContractAggregator,
)


def _assigned(*, interval: int, owner: str, code: str) -> AssignedWithdrawalContractV1:
    quarter = interval
    return AssignedWithdrawalContractV1(
        periodo="202606",
        fecha_operacional=date(2026, 6, 1),
        hora_operacional=1,
        cuarto_hora=quarter,
        hora_mes_operacional=1,
        intervalo_operacional=f"20260601_01_{quarter}",
        timestamp_referencia=f"2026-06-01T00:{(quarter - 1) * 15:02d}:00",
        timestamp_referencia_ambigua=False,
        zona=ZoneId.Z2,
        nombre_barra_retiro="BARRA",
        tension_retiro_kv=23,
        clave="CLAVE",
        nombre_corto=owner,
        descripcion="Retiro",
        metodo_asignacion=AssignmentMethod.ASIGNACION_DX,
        factor_asignacion_agregado=Decimal("0.5"),
        participacion_contractual=Decimal("0.5"),
        factor_contractual_sobre_retiro=Decimal("0.25"),
        energia_retiro_original_kwh=Decimal("100"),
        energia_asignada_agregada_kwh=Decimal("50"),
        energia_asignada_contractual_kwh=Decimal("25"),
        concesionaria_id="CGE",
        concesionaria_nombre="CGE Distribución S.A.",
        distribuidora_id="CGE_Z2",
        grupo_balance_id="SUM_CGE",
        grupo_balance_fuente=owner,
        bloque_id=ContractBlock.A,
        codigo_contrato_cne=code,
        suministrador_id="ENEL_GENERACION",
        suministrador_nombre_fuente="Enel Generación Chile S.A.",
    )


def _meta(row: AssignedWithdrawalContractV1) -> DenseIntervalMeta:
    return DenseIntervalMeta(
        periodo=row.periodo,
        fecha_operacional=row.fecha_operacional.isoformat(),
        hora_operacional=row.hora_operacional,
        cuarto_hora=row.cuarto_hora,
        hora_mes_operacional=row.hora_mes_operacional,
        intervalo_operacional=row.intervalo_operacional,
        timestamp_referencia=row.timestamp_referencia or "",
        timestamp_referencia_ambigua=("true" if row.timestamp_referencia_ambigua else "false"),
    )


def _static(row: AssignedWithdrawalContractV1, point: str) -> DensePurchaseStatic:
    return DensePurchaseStatic(
        barra_punto_compra=point,
        nombre_corto=row.nombre_corto,
        concesionaria_id=row.concesionaria_id,
        concesionaria_nombre=row.concesionaria_nombre,
        distribuidora_id=row.distribuidora_id,
        grupo_balance_id=row.grupo_balance_id,
        grupo_balance_fuente=row.grupo_balance_fuente,
        bloque_id=row.bloque_id.value,
        metodo_asignacion=row.metodo_asignacion.value,
        codigo_contrato_cne=row.codigo_contrato_cne,
        suministrador_id=row.suministrador_id,
        suministrador_nombre_fuente=row.suministrador_nombre_fuente,
        participacion_contractual=str(row.participacion_contractual),
    )


def test_dense_engine_matches_sqlite_models_and_order(tmp_path: Path) -> None:
    contributions = (
        (
            _assigned(interval=1, owner="SUM_CGE_A", code="2025/02_A"),
            "P2",
            Decimal("1.0000000000004"),
            True,
        ),
        (
            _assigned(interval=1, owner="SUM_CGE_A", code="2025/02_A"),
            "P2",
            Decimal("2.0000000000004"),
            False,
        ),
        (
            _assigned(interval=1, owner="SUM_CGE_B", code="2025/02_B"),
            "P1",
            Decimal("-0.5000000000005"),
            True,
        ),
        (_assigned(interval=2, owner="SUM_CGE_A", code="2025/02_A"), "P2", Decimal("4.25"), True),
    )

    sqlite_path = tmp_path / "expected.sqlite"
    with PurchaseContractAggregator(sqlite_path, batch_size=2) as sqlite:
        for row, point, energy, _first in contributions:
            sqlite.add_routed(row, purchase_point=point, energy=energy)
        sqlite.finish()
        expected = list(sqlite.rows())

    dense = DensePurchaseContractAggregator(zone="Z2")
    for row, point, energy, first in contributions:
        slot = dense.register_interval(_meta(row))
        dense.add_contribution(
            interval_slot=slot,
            static=_static(row, point),
            energy=energy,
            first_contract_for_source=first,
        )

    expected_csv = tmp_path / "expected.csv"
    observed_csv = tmp_path / "observed.csv"
    write_contractual_csv_atomic(expected_csv, PurchasePointContractEnergyV1, expected)

    fields = PurchasePointContractEnergyV1.csv_fields()
    observed = [
        PurchasePointContractEnergyV1.model_validate(dict(zip(fields, values, strict=True)))
        for values in dense.iter_detail_rows()
    ]

    write_contractual_csv_atomic(observed_csv, PurchasePointContractEnergyV1, observed)

    assert observed == expected
    assert observed_csv.read_bytes() == expected_csv.read_bytes()
    assert dense.metrics().raw_route_contributions == len(contributions)
    assert dense.metrics().aggregated_rows == len(expected)
    assert dense.metrics().detail_energy_scaled == dense.metrics().aggregate_energy_scaled
