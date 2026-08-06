"""Pruebas de los contratos canónicos de artefactos MA/DVC."""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from typing import TypedDict

import pytest
from pydantic import ValidationError

from licitacion_2025_02.domain.artifacts import (
    ARTIFACT_MODELS,
    DVCHourV2,
    DVCIntervalV2,
    EnergiaPuntoCompraIntervalV2,
    MAIntervalV2,
    RetiroAsignadoIntervalV2,
)
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.models import MaBand

pytestmark = pytest.mark.artifact


class OperationalFields(TypedDict):
    """Campos temporales válidos compartidos por artefactos intervalares."""

    periodo: str
    fecha_operacional: date
    hora_operacional: int
    cuarto_hora: int
    hora_mes_operacional: int
    intervalo_operacional: str
    timestamp_referencia: str
    timestamp_referencia_ambigua: bool


@pytest.fixture
def operational_fields() -> OperationalFields:
    return {
        "periodo": "202606",
        "fecha_operacional": date(2026, 6, 1),
        "hora_operacional": 1,
        "cuarto_hora": 1,
        "hora_mes_operacional": 1,
        "intervalo_operacional": "20260601_01_1",
        "timestamp_referencia": "2026-06-01T00:00",
        "timestamp_referencia_ambigua": False,
    }


def test_all_schema_fields_are_unique_and_snake_case() -> None:
    snake_case = re.compile(r"^[a-z][a-z0-9_]*$")
    for model_type in ARTIFACT_MODELS:
        fields = model_type.csv_fields()
        assert len(fields) == len(set(fields))
        assert fields[:2] == ("schema_version", "artifact_type")
        assert all(snake_case.fullmatch(field) for field in fields)


def test_ma_interval_validates_identity(
    operational_fields: OperationalFields,
) -> None:
    record = MAIntervalV2(
        **operational_fields,
        zona=ZoneId.Z2,
        barra_oferta="A.JAHUEL",
        tension_oferta_kv=220,
        cmg_usd_mwh=Decimal("50"),
        precio_energia_indexado_usd_mwh=Decimal("99.6459603974915382"),
        pci_usd_mwh=Decimal("99.6459603974915382"),
        pmme_usd_mwh=Decimal("86.072"),
        limite_inferior_usd_mwh=Decimal("25.8216"),
        limite_activacion_inferior_usd_mwh=Decimal("43.0360"),
        limite_activacion_superior_usd_mwh=Decimal("129.1080"),
        limite_superior_usd_mwh=Decimal("146.3224"),
        banda_ma=MaBand.CENTRAL_NO_ADJUSTMENT,
        mai_usd_mwh=Decimal("0"),
        fuente_cmg="data/processed/202606/ma/15min/cmg.csv",
        metodologia_calculo="ma_dvc_15min_valoriza_luego_agrega",
        motor_calculo="python_decimal",
    )

    assert record.zona is ZoneId.Z2
    assert record.to_csv_row()["schema_version"] == "2.0.0"
    assert record.to_csv_row()["artifact_type"] == "ma_interval"


def test_ma_interval_rejects_wrong_mai(
    operational_fields: OperationalFields,
) -> None:
    with pytest.raises(ValidationError, match="MAi debe ser igual"):
        MAIntervalV2(
            **operational_fields,
            zona=ZoneId.Z2,
            barra_oferta="A.JAHUEL",
            tension_oferta_kv=220,
            cmg_usd_mwh=Decimal("50"),
            precio_energia_indexado_usd_mwh=Decimal("100"),
            pci_usd_mwh=Decimal("100"),
            pmme_usd_mwh=Decimal("86.072"),
            limite_inferior_usd_mwh=Decimal("25.8216"),
            limite_activacion_inferior_usd_mwh=Decimal("43.0360"),
            limite_activacion_superior_usd_mwh=Decimal("129.1080"),
            limite_superior_usd_mwh=Decimal("146.3224"),
            banda_ma=MaBand.CENTRAL_NO_ADJUSTMENT,
            mai_usd_mwh=Decimal("1"),
            fuente_cmg="cmg.csv",
            metodologia_calculo="metodo",
            motor_calculo="python_decimal",
        )


def test_assigned_withdrawal_validates_energy(
    operational_fields: OperationalFields,
) -> None:
    record = RetiroAsignadoIntervalV2(
        **operational_fields,
        zona=ZoneId.Z3,
        nombre_barra_retiro="BARRA",
        tension_retiro_kv=23,
        clave="CLAVE",
        nombre_corto="SUM_X",
        metodo_asignacion="ASIGNACION_DX",
        factor_asignacion=Decimal("0.25"),
        energia_retiro_original_kwh=Decimal("-100"),
        energia_asignada_kwh=Decimal("-25"),
    )
    assert record.energia_asignada_kwh == Decimal("-25")


def test_purchase_point_energy_has_no_duplicate_alias_columns(
    operational_fields: OperationalFields,
) -> None:
    record = EnergiaPuntoCompraIntervalV2(
        **operational_fields,
        zona=ZoneId.Z2,
        barra_punto_compra="ALTO JAHUEL 220",
        energia_punto_compra_kwh=Decimal("-25"),
        source_rows_count=2,
    )
    row = record.to_csv_row()
    assert "Barra_Pto_Compra" not in row
    assert "medida_3" not in row
    assert row["barra_punto_compra"] == "ALTO JAHUEL 220"


def test_dvc_interval_validates_formulas(
    operational_fields: OperationalFields,
) -> None:
    record = DVCIntervalV2(
        **operational_fields,
        zona=ZoneId.Z2,
        barra_punto_compra="ALTO JAHUEL 220",
        energia_punto_compra_kwh=Decimal("-1000"),
        fm_punto_compra=Decimal("1.0811"),
        fm_punto_oferta=Decimal("1.0811"),
        factor_modulacion=Decimal("1"),
        energia_equivalente_mwh=Decimal("1"),
        mai_usd_mwh=Decimal("-20"),
        dvc_usd=Decimal("-20"),
        source_rows_count=4,
        metodologia_calculo="15min_valoriza_luego_agrega",
    )
    assert record.dvc_usd == Decimal("-20")


def test_dvc_hour_validates_totals() -> None:
    record = DVCHourV2(
        periodo="202606",
        fecha_operacional=date(2026, 6, 1),
        hora_operacional=1,
        hora_mes_operacional=1,
        timestamp_referencia_hora="2026-06-01T00:00",
        timestamp_referencia_ambigua=False,
        intervalos_z2=4,
        intervalos_z3=4,
        energia_equivalente_z2_mwh=Decimal("2"),
        energia_equivalente_z3_mwh=Decimal("3"),
        energia_equivalente_total_mwh=Decimal("5"),
        dvc_z2_usd=Decimal("-20"),
        dvc_z3_usd=Decimal("-15"),
        dvc_total_usd=Decimal("-35"),
        mai_equivalente_z2_usd_mwh=Decimal("-10"),
        mai_equivalente_z3_usd_mwh=Decimal("-5"),
        metodologia_calculo="15min_valoriza_luego_agrega",
    )
    assert record.dvc_total_usd == Decimal("-35")
