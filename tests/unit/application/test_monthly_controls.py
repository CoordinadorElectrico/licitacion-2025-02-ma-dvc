"""Pruebas de controles mínimos de una corrida mensual."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TypedDict

from licitacion_2025_02.application.monthly_controls import run_monthly_controls
from licitacion_2025_02.application.monthly_workflow import MonthlyPaths
from licitacion_2025_02.application.project_configuration import load_project_configuration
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

ROOT = Path(__file__).resolve().parents[3]


class OperationalFields(TypedDict):
    periodo: str
    fecha_operacional: date
    hora_operacional: int
    cuarto_hora: int
    hora_mes_operacional: int
    intervalo_operacional: str
    timestamp_referencia: str | None
    timestamp_referencia_ambigua: bool
    zona: ZoneId


def _paths(tmp_path: Path) -> MonthlyPaths:
    dummy = tmp_path / "dummy"
    return MonthlyPaths(
        raw_cmg=dummy,
        balance_files=(dummy,),
        owners_master=dummy,
        assignment_dx=dummy,
        fr_workbook=dummy,
        withdrawal_bar_dictionary=dummy,
        purchase_points=dummy,
        cge_restrictions=dummy,
        losses_workbook=dummy,
        cpi_dataset=dummy,
        modulation_dataset=dummy,
        ma_template=dummy,
        cmg_by_zone={ZoneId.Z2: dummy, ZoneId.Z3: dummy},
        ma_by_zone={
            ZoneId.Z2: tmp_path / "ma_z2.csv",
            ZoneId.Z3: tmp_path / "ma_z3.csv",
        },
        ma_summary=dummy,
        ma_manifest=dummy,
        withdrawals=dummy,
        withdrawals_manifest=dummy,
        allocation_factors=dummy,
        allocation_manifest=dummy,
        assigned_withdrawals_by_zone={
            ZoneId.Z2: tmp_path / "assigned_z2.csv",
            ZoneId.Z3: tmp_path / "assigned_z3.csv",
        },
        assigned_withdrawals_manifest=dummy,
        reference_factors=dummy,
        reference_factors_manifest=dummy,
        losses=dummy,
        losses_manifest=dummy,
        purchase_energy_by_zone={
            ZoneId.Z2: tmp_path / "purchase_z2.csv",
            ZoneId.Z3: tmp_path / "purchase_z3.csv",
        },
        purchase_energy_manifest=dummy,
        dvc_interval=tmp_path / "dvc_interval.csv",
        dvc_hour=tmp_path / "dvc_hour.csv",
        dvc_summary=dummy,
        dvc_manifest=dummy,
        dvc_workbook=dummy,
        ma_workbook=dummy,
        ma_workbook_manifest=dummy,
        controls_report=tmp_path / "controls.json",
    )


def _ma_rows(zone: ZoneId) -> list[MAIntervalV2]:
    rows: list[MAIntervalV2] = []
    for index in range(2880):
        day = index // 96 + 1
        within_day = index % 96
        hour = within_day // 4 + 1
        quarter = within_day % 4 + 1
        rows.append(
            MAIntervalV2(
                periodo="202606",
                fecha_operacional=date(2026, 6, day),
                hora_operacional=hour,
                cuarto_hora=quarter,
                hora_mes_operacional=index // 4 + 1,
                intervalo_operacional=f"202606{day:02d}_{hour:02d}_{quarter}",
                timestamp_referencia=None,
                timestamp_referencia_ambigua=False,
                zona=zone,
                barra_oferta="A.JAHUEL" if zone == ZoneId.Z2 else "CHARRUA",
                tension_oferta_kv=220,
                cmg_usd_mwh=Decimal("80"),
                precio_energia_indexado_usd_mwh=Decimal("100"),
                pci_usd_mwh=Decimal("100"),
                pmme_usd_mwh=Decimal("86.072"),
                limite_inferior_usd_mwh=Decimal("25.8216"),
                limite_activacion_inferior_usd_mwh=Decimal("43.0360"),
                limite_activacion_superior_usd_mwh=Decimal("129.1080"),
                limite_superior_usd_mwh=Decimal("146.3224"),
                banda_ma=MaBand.CENTRAL_NO_ADJUSTMENT,
                mai_usd_mwh=Decimal("0"),
                fuente_cmg="fixture.csv",
                metodologia_calculo="test",
                motor_calculo="python_decimal",
            )
        )
    return rows


def _operational_fields(zone: ZoneId) -> OperationalFields:
    return {
        "periodo": "202606",
        "fecha_operacional": date(2026, 6, 1),
        "hora_operacional": 1,
        "cuarto_hora": 1,
        "hora_mes_operacional": 1,
        "intervalo_operacional": "20260601_01_1",
        "timestamp_referencia": None,
        "timestamp_referencia_ambigua": False,
        "zona": zone,
    }


def test_monthly_controls_accept_complete_canonical_outputs(tmp_path: Path) -> None:
    project = load_project_configuration(ROOT)
    paths = _paths(tmp_path)
    for zone in (ZoneId.Z2, ZoneId.Z3):
        write_artifact_csv(paths.ma_by_zone[zone], MAIntervalV2, _ma_rows(zone))
        write_artifact_csv(
            paths.assigned_withdrawals_by_zone[zone],
            RetiroAsignadoIntervalV2,
            [
                RetiroAsignadoIntervalV2(
                    **_operational_fields(zone),
                    nombre_barra_retiro="BARRA",
                    tension_retiro_kv=13,
                    clave="CLAVE",
                    nombre_corto="SUM_TEST",
                    descripcion=None,
                    metodo_asignacion="directo",
                    factor_asignacion=Decimal("1"),
                    energia_retiro_original_kwh=Decimal("-1000"),
                    energia_asignada_kwh=Decimal("-1000"),
                )
            ],
        )
        write_artifact_csv(
            paths.purchase_energy_by_zone[zone],
            EnergiaPuntoCompraIntervalV2,
            [
                EnergiaPuntoCompraIntervalV2(
                    **_operational_fields(zone),
                    barra_punto_compra="ALTO JAHUEL 220",
                    energia_punto_compra_kwh=Decimal("-1000"),
                    source_rows_count=1,
                )
            ],
        )

    write_artifact_csv(
        paths.dvc_interval,
        DVCIntervalV2,
        [
            DVCIntervalV2(
                **_operational_fields(ZoneId.Z2),
                barra_punto_compra="ALTO JAHUEL 220",
                energia_punto_compra_kwh=Decimal("-1000"),
                fm_punto_compra=Decimal("1"),
                fm_punto_oferta=Decimal("1"),
                factor_modulacion=Decimal("1"),
                energia_equivalente_mwh=Decimal("1"),
                mai_usd_mwh=Decimal("0"),
                dvc_usd=Decimal("0"),
                source_rows_count=1,
                metodologia_calculo="test",
            )
        ],
    )
    write_artifact_csv(
        paths.dvc_hour,
        DVCHourV2,
        [
            DVCHourV2(
                periodo="202606",
                fecha_operacional=date(2026, 6, index // 24 + 1),
                hora_operacional=index % 24 + 1,
                hora_mes_operacional=index + 1,
                timestamp_referencia_hora=None,
                timestamp_referencia_ambigua=False,
                intervalos_z2=4,
                intervalos_z3=4,
                energia_equivalente_z2_mwh=Decimal("0"),
                energia_equivalente_z3_mwh=Decimal("0"),
                energia_equivalente_total_mwh=Decimal("0"),
                dvc_z2_usd=Decimal("0"),
                dvc_z3_usd=Decimal("0"),
                dvc_total_usd=Decimal("0"),
                mai_equivalente_z2_usd_mwh=None,
                mai_equivalente_z3_usd_mwh=None,
                metodologia_calculo="test",
            )
            for index in range(720)
        ],
    )

    report = run_monthly_controls(project, "2026-06", paths)

    assert report.status == "PASS"
    assert paths.controls_report.is_file()
