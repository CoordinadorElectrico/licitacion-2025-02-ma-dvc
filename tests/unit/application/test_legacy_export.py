"""Pruebas del exportador explícito al esquema histórico v0.3."""

from __future__ import annotations

import csv
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TypedDict

import pytest

from licitacion_2025_02.application.legacy_export import export_v03
from licitacion_2025_02.domain.artifacts import (
    DVCHourV2,
    DVCIntervalV2,
    EnergiaPuntoCompraIntervalV2,
    MAIntervalV2,
    RetiroAsignadoIntervalV2,
)
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.models import MaBand
from licitacion_2025_02.infrastructure.artifact_io import write_artifact_csv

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


def operational() -> OperationalFields:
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


def create_artifacts(root: Path) -> None:
    op = operational()
    zones = (
        ("z2", ZoneId.Z2, "A.JAHUEL"),
        ("z3", ZoneId.Z3, "CHARRUA"),
    )

    for zone_filename, zone_id, bar in zones:
        write_artifact_csv(
            root
            / "data"
            / "processed"
            / "202606"
            / "ma"
            / "mai_15min"
            / f"mai_15min__{zone_filename}__202606.csv",
            MAIntervalV2,
            [
                MAIntervalV2(
                    **op,
                    zona=zone_id,
                    barra_oferta=bar,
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
                    mai_usd_mwh=Decimal("0"),
                    fuente_cmg="cmg.csv",
                    metodologia_calculo="metodo",
                    motor_calculo="python_decimal",
                )
            ],
        )
        write_artifact_csv(
            root
            / "data"
            / "processed"
            / "202606"
            / "dvc"
            / "retiros_asignados_15min"
            / f"retiros_asignados_15min__{zone_filename}__202606.csv",
            RetiroAsignadoIntervalV2,
            [
                RetiroAsignadoIntervalV2(
                    **op,
                    zona=zone_id,
                    nombre_barra_retiro="BARRA",
                    tension_retiro_kv=23,
                    clave="CLAVE",
                    nombre_corto="SUM_X",
                    metodo_asignacion="DIRECTO",
                    factor_asignacion=Decimal("1"),
                    energia_retiro_original_kwh=Decimal("-100"),
                    energia_asignada_kwh=Decimal("-100"),
                )
            ],
        )
        write_artifact_csv(
            root
            / "data"
            / "processed"
            / "202606"
            / "dvc"
            / "pto_compra_15min"
            / f"energia_pto_compra_15min__{zone_filename}__202606.csv",
            EnergiaPuntoCompraIntervalV2,
            [
                EnergiaPuntoCompraIntervalV2(
                    **op,
                    zona=zone_id,
                    barra_punto_compra="PUNTO 220",
                    energia_punto_compra_kwh=Decimal("-100"),
                    source_rows_count=1,
                )
            ],
        )

    dvc_rows = [
        DVCIntervalV2(
            **op,
            zona=zone_id,
            barra_punto_compra="PUNTO 220",
            energia_punto_compra_kwh=Decimal("-1000"),
            fm_punto_compra=Decimal("1"),
            fm_punto_oferta=Decimal("1"),
            factor_modulacion=Decimal("1"),
            energia_equivalente_mwh=Decimal("1"),
            mai_usd_mwh=Decimal("-10"),
            dvc_usd=Decimal("-10"),
            source_rows_count=1,
            metodologia_calculo="metodo",
        )
        for zone_id in (ZoneId.Z2, ZoneId.Z3)
    ]
    write_artifact_csv(
        root / "reports" / "dvc" / "202606" / "dvc_15min__202606.csv",
        DVCIntervalV2,
        dvc_rows,
    )
    write_artifact_csv(
        root / "reports" / "dvc" / "202606" / "dvc_horario__202606.csv",
        DVCHourV2,
        [
            DVCHourV2(
                periodo="202606",
                fecha_operacional=date(2026, 6, 1),
                hora_operacional=1,
                hora_mes_operacional=1,
                timestamp_referencia_hora="2026-06-01T00:00",
                timestamp_referencia_ambigua=False,
                intervalos_z2=1,
                intervalos_z3=1,
                energia_equivalente_z2_mwh=Decimal("1"),
                energia_equivalente_z3_mwh=Decimal("1"),
                energia_equivalente_total_mwh=Decimal("2"),
                dvc_z2_usd=Decimal("-10"),
                dvc_z3_usd=Decimal("-10"),
                dvc_total_usd=Decimal("-20"),
                mai_equivalente_z2_usd_mwh=Decimal("-10"),
                mai_equivalente_z3_usd_mwh=Decimal("-10"),
                metodologia_calculo="metodo",
            )
        ],
    )


def test_export_v03_creates_legacy_artifacts(tmp_path: Path) -> None:
    create_artifacts(tmp_path)
    output = tmp_path / "export"

    report = export_v03(tmp_path, "2026-06", output_dir=output)

    assert len(report.artifacts) == 8
    ma_path = output / "mai_15min__z2__202606.csv"
    with ma_path.open("r", encoding="utf-8", newline="") as file:
        row = next(csv.DictReader(file, delimiter=";"))
    assert row["precio_contrato_usd_mwh"] == "100"
    assert "schema_version" not in row
