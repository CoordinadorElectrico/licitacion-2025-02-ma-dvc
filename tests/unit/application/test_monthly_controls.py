"""Pruebas del framework formal de controles mensuales."""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import TypedDict

from licitacion_2025_02.application.monthly_controls import run_monthly_controls
from licitacion_2025_02.application.monthly_workflow import MonthlyPaths
from licitacion_2025_02.application.project_configuration import (
    ProjectConfiguration,
    load_project_configuration,
)
from licitacion_2025_02.domain.artifacts import (
    DVCHourV2,
    DVCIntervalV2,
    EnergiaPuntoCompraIntervalV2,
    MAIntervalV2,
    RetiroAsignadoIntervalV2,
)
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.models import MaBand
from licitacion_2025_02.domain.pricing import calculate_indexed_energy_price
from licitacion_2025_02.infrastructure.artifact_io import write_artifact_csv
from licitacion_2025_02.infrastructure.csv_io import write_csv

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


def _write_text(path: Path, text: str = "fixture\n") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def _paths(tmp_path: Path, project_root: Path) -> MonthlyPaths:
    raw_cmg = _write_text(tmp_path / "cmg2606_15min_formateado.csv")
    balance = _write_text(tmp_path / "Medidas_Valorizadas_202606.csv")
    owners = _write_text(tmp_path / "owners.csv")
    contractual_dimensions = _write_text(tmp_path / "contractual_dimensions.csv")
    assignment_dx = _write_text(tmp_path / "Asignacion DX 2606Def.csv")
    fr_workbook = _write_text(tmp_path / "fr.xlsx")
    dictionary = _write_text(tmp_path / "dictionary.csv")
    purchase_points = _write_text(tmp_path / "purchase_points.csv")
    restrictions = _write_text(tmp_path / "restrictions.csv")
    losses_workbook = _write_text(tmp_path / "losses.xlsx")
    template = _write_text(tmp_path / "template.xlsx")

    paths = MonthlyPaths(
        raw_cmg=raw_cmg,
        balance_files=(balance,),
        owners_master=owners,
        contractual_dimensions=contractual_dimensions,
        assignment_dx=assignment_dx,
        fr_workbook=fr_workbook,
        withdrawal_bar_dictionary=dictionary,
        purchase_points=purchase_points,
        cge_restrictions=restrictions,
        losses_workbook=losses_workbook,
        cpi_dataset=project_root / "inputs/reference/cpi/cpi_cne.csv",
        modulation_dataset=(
            project_root / "inputs/reference/modulation/modulacion_energia__ds_4t_2026.csv"
        ),
        ma_template=template,
        cmg_by_zone={ZoneId.Z2: tmp_path / "cmg_z2.csv", ZoneId.Z3: tmp_path / "cmg_z3.csv"},
        ma_by_zone={ZoneId.Z2: tmp_path / "ma_z2.csv", ZoneId.Z3: tmp_path / "ma_z3.csv"},
        ma_summary=tmp_path / "ma_summary.json",
        ma_manifest=tmp_path / "ma_manifest.json",
        withdrawals=tmp_path / "withdrawals.csv",
        withdrawals_manifest=tmp_path / "withdrawals_manifest.json",
        allocation_factors=tmp_path / "allocation.csv",
        allocation_manifest=tmp_path / "allocation_manifest.json",
        contract_portions=tmp_path / "contract_portions.csv",
        contract_portions_manifest=tmp_path / "contract_portions_manifest.json",
        assigned_withdrawals_by_zone={
            ZoneId.Z2: tmp_path / "assigned_z2.csv",
            ZoneId.Z3: tmp_path / "assigned_z3.csv",
        },
        assigned_withdrawals_manifest=tmp_path / "assigned_manifest.json",
        assigned_withdrawals_contract_by_zone={
            ZoneId.Z2: tmp_path / "assigned_contract_z2.csv",
            ZoneId.Z3: tmp_path / "assigned_contract_z3.csv",
        },
        assigned_withdrawals_contract_manifest=(tmp_path / "assigned_contract_manifest.json"),
        reference_factors=tmp_path / "fr.csv",
        reference_factors_manifest=tmp_path / "fr_manifest.json",
        losses=tmp_path / "losses.csv",
        losses_manifest=tmp_path / "losses_manifest.json",
        purchase_energy_by_zone={
            ZoneId.Z2: tmp_path / "purchase_z2.csv",
            ZoneId.Z3: tmp_path / "purchase_z3.csv",
        },
        purchase_energy_manifest=tmp_path / "purchase_manifest.json",
        purchase_energy_contract_by_zone={
            ZoneId.Z2: tmp_path / "purchase_contract_z2.csv",
            ZoneId.Z3: tmp_path / "purchase_contract_z3.csv",
        },
        purchase_energy_contract_manifest=tmp_path / "purchase_contract_manifest.json",
        dvc_interval=tmp_path / "dvc_interval.csv",
        dvc_hour=tmp_path / "dvc_hour.csv",
        dvc_summary=tmp_path / "dvc_summary.json",
        dvc_manifest=tmp_path / "dvc_manifest.json",
        dvc_workbook=tmp_path / "dvc.xlsx",
        dvc_contract_interval=tmp_path / "dvc_contract_interval.csv",
        dvc_contract_summary_csv=tmp_path / "dvc_contract_summary.csv",
        dvc_contract_summary_json=tmp_path / "dvc_contract_summary.json",
        dvc_contract_reconciliation=tmp_path / "dvc_contract_reconciliation.json",
        dvc_contract_manifest=tmp_path / "dvc_contract_manifest.json",
        ma_workbook=tmp_path / "ma.xlsx",
        ma_workbook_manifest=tmp_path / "ma_workbook_manifest.json",
        controls_report=tmp_path / "validation_report.json",
        controls_report_csv=tmp_path / "validation_report.csv",
        controls_report_xlsx=tmp_path / "validation_report.xlsx",
    )
    for manifest in (
        paths.ma_manifest,
        paths.withdrawals_manifest,
        paths.allocation_manifest,
        paths.contract_portions_manifest,
        paths.assigned_withdrawals_manifest,
        paths.assigned_withdrawals_contract_manifest,
        paths.reference_factors_manifest,
        paths.losses_manifest,
        paths.purchase_energy_manifest,
        paths.purchase_energy_contract_manifest,
        paths.dvc_manifest,
        paths.dvc_contract_manifest,
    ):
        _write_text(manifest, '{"status":"OK"}\n')
    _write_text(
        paths.dvc_contract_reconciliation,
        json.dumps(
            {
                "status": "PASS",
                "equivalent_energy_delta_mwh": "0",
                "dvc_delta_usd": "0",
                "issues": [],
            }
        )
        + "\n",
    )
    return paths


def _operational_fields(zone: ZoneId, index: int) -> OperationalFields:
    day = index // 96 + 1
    within_day = index % 96
    hour = within_day // 4 + 1
    quarter = within_day % 4 + 1
    return {
        "periodo": "202606",
        "fecha_operacional": date(2026, 6, day),
        "hora_operacional": hour,
        "cuarto_hora": quarter,
        "hora_mes_operacional": index // 4 + 1,
        "intervalo_operacional": f"202606{day:02d}_{hour:02d}_{quarter}",
        "timestamp_referencia": None,
        "timestamp_referencia_ambigua": False,
        "zona": zone,
    }


def _prepare_outputs(
    tmp_path: Path,
) -> tuple[ProjectConfiguration, MonthlyPaths]:
    project = load_project_configuration(ROOT)
    paths = _paths(tmp_path, project.repo_root)
    price = calculate_indexed_energy_price(
        project.contract,
        project.cpi_observations(),
        "2026-06",
    ).price_energy_usd_mwh
    thresholds = project.contract.thresholds

    for zone in (ZoneId.Z2, ZoneId.Z3):
        point = project.offer_point(zone)
        ma_rows = [
            MAIntervalV2(
                **_operational_fields(zone, index),
                barra_oferta=point.source_bar_name,
                tension_oferta_kv=point.tension_kv,
                cmg_usd_mwh=Decimal("80"),
                precio_energia_indexado_usd_mwh=price,
                pci_usd_mwh=price,
                pmme_usd_mwh=project.contract.ma.pmme_usd_mwh,
                limite_inferior_usd_mwh=thresholds.lower_cap_usd_mwh,
                limite_activacion_inferior_usd_mwh=thresholds.lower_trigger_usd_mwh,
                limite_activacion_superior_usd_mwh=thresholds.upper_trigger_usd_mwh,
                limite_superior_usd_mwh=thresholds.upper_cap_usd_mwh,
                banda_ma=MaBand.CENTRAL_NO_ADJUSTMENT,
                mai_usd_mwh=Decimal("0"),
                fuente_cmg="fixture.csv",
                metodologia_calculo="test",
                motor_calculo="python_decimal",
            )
            for index in range(2880)
        ]
        write_artifact_csv(paths.ma_by_zone[zone], MAIntervalV2, ma_rows)
        write_artifact_csv(
            paths.assigned_withdrawals_by_zone[zone],
            RetiroAsignadoIntervalV2,
            [
                RetiroAsignadoIntervalV2(
                    **_operational_fields(zone, 0),
                    nombre_barra_retiro="BARRA",
                    tension_retiro_kv=13,
                    clave=f"CLAVE_{zone.value}",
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
                    **_operational_fields(zone, 0),
                    barra_punto_compra=point.modulation_bar_name,
                    energia_punto_compra_kwh=Decimal("-1000"),
                    source_rows_count=1,
                )
            ],
        )

    write_csv(
        paths.allocation_factors,
        (
            "nombre_corto",
            "zona_licitacion",
            "metodo_asignacion",
            "energia_total_kwh_dx",
            "energia_licitacion_2025_02_kwh",
            "factor_licitacion_2025_02",
            "estado",
        ),
        [
            {
                "nombre_corto": "SUM_TEST",
                "zona_licitacion": "Z2",
                "metodo_asignacion": "directo",
                "energia_total_kwh_dx": "-1000",
                "energia_licitacion_2025_02_kwh": "-1000",
                "factor_licitacion_2025_02": "1",
                "estado": "OK",
            }
        ],
        ";",
    )
    write_csv(
        paths.reference_factors,
        ("barra_retiro_fr", "sistema", "Barra_Pto_Compra", "fr"),
        [
            {
                "barra_retiro_fr": "BARRA",
                "sistema": "A",
                "Barra_Pto_Compra": "ALTO JAHUEL 220",
                "fr": "1",
            }
        ],
        ";",
    )
    write_csv(
        paths.losses,
        ("mes", "sistema", "factor_perdidas"),
        [{"mes": "2026-06-01", "sistema": "A", "factor_perdidas": "1"}],
        ";",
    )

    dvc_interval_rows: list[DVCIntervalV2] = []
    dvc_hour_rows: list[DVCHourV2] = []
    for hour_index in range(720):
        interval_index = hour_index * 4
        for zone in (ZoneId.Z2, ZoneId.Z3):
            point = project.offer_point(zone)
            dvc_interval_rows.append(
                DVCIntervalV2(
                    **_operational_fields(zone, interval_index),
                    barra_punto_compra=point.modulation_bar_name,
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
            )
        dvc_hour_rows.append(
            DVCHourV2(
                periodo="202606",
                fecha_operacional=date(2026, 6, hour_index // 24 + 1),
                hora_operacional=hour_index % 24 + 1,
                hora_mes_operacional=hour_index + 1,
                timestamp_referencia_hora=None,
                timestamp_referencia_ambigua=False,
                intervalos_z2=1,
                intervalos_z3=1,
                energia_equivalente_z2_mwh=Decimal("1"),
                energia_equivalente_z3_mwh=Decimal("1"),
                energia_equivalente_total_mwh=Decimal("2"),
                dvc_z2_usd=Decimal("0"),
                dvc_z3_usd=Decimal("0"),
                dvc_total_usd=Decimal("0"),
                mai_equivalente_z2_usd_mwh=Decimal("0"),
                mai_equivalente_z3_usd_mwh=Decimal("0"),
                metodologia_calculo="test",
            )
        )
    write_artifact_csv(paths.dvc_interval, DVCIntervalV2, dvc_interval_rows)
    write_artifact_csv(paths.dvc_hour, DVCHourV2, dvc_hour_rows)
    _write_text(
        paths.dvc_summary,
        json.dumps(
            {
                "metrics": {
                    "energia_eq_z2_mwh": 720,
                    "energia_eq_z3_mwh": 720,
                    "DVC_zona2_usd": 0,
                    "DVC_zona3_usd": 0,
                }
            }
        )
        + "\n",
    )
    return project, paths


def test_monthly_controls_write_three_formal_outputs(tmp_path: Path) -> None:
    project, paths = _prepare_outputs(tmp_path)

    report = run_monthly_controls(project, "2026-06", paths)

    assert report.status.value == "WARNING"
    assert report.passed
    assert report.summary.failed == 0
    assert report.summary.warnings == 2
    assert paths.controls_report.is_file()
    assert paths.controls_report_csv.is_file()
    assert paths.controls_report_xlsx.is_file()
    assert {check.category.value for check in report.checks} >= {
        "inputs",
        "contract",
        "price_ma",
        "energy",
        "calendar",
        "dvc",
        "performance",
        "run_integrity",
    }
