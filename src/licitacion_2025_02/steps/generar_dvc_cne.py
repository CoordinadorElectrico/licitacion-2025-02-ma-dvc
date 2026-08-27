#!/usr/bin/env python3
"""Valoriza DVC por identidad CNE y deriva las salidas agregadas v2."""

from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import Any

from openpyxl import Workbook

from licitacion_2025_02.application.contractual_dvc_fast_path import (
    ContractualDvcZoneResult,
    ContractualDvcZoneTask,
    run_contractual_dvc_zone,
)
from licitacion_2025_02.application.contractual_dvc_service import (
    ContractSummaryAccumulator,
    DvcV2Accumulator,
)
from licitacion_2025_02.application.dvc_fast_path import (
    CompiledModulation,
    aggregate_dvc_hour_rows_fast,
    compile_modulations,
)
from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.application.run_context import utc_now_iso
from licitacion_2025_02.domain.artifacts import DVCIntervalV2, DVCHourV2
from licitacion_2025_02.domain.calendar import (
    calendar_metrics_from_interval_rows,
    calendar_validation_row,
    expected_profile_for_period,
    raise_if_critical,
)
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import (
    DVCContractIntervalV1,
    PurchasePointContractEnergyV1,
)
from licitacion_2025_02.domain.period import parse_period
from licitacion_2025_02.domain.units import decimal_to_text
from licitacion_2025_02.infrastructure.config import (
    load_calendar_config,
    load_json,
    write_json_atomic,
)
from licitacion_2025_02.infrastructure.contractual_fast_io import (
    concatenate_contractual_csv_atomic,
)
from licitacion_2025_02.infrastructure.csv_io import normalize_text, write_csv
from licitacion_2025_02.infrastructure.hashing import sha256_file
from licitacion_2025_02.infrastructure.logging import configure_logging
from licitacion_2025_02.infrastructure.paths import find_project_root, resolve_path
from licitacion_2025_02.infrastructure.process_memory import (
    effective_worker_count,
    peak_rss_bytes,
)
from licitacion_2025_02.infrastructure.workbook_io import save_workbook_atomic
from licitacion_2025_02.steps.generar_reporte_dvc_excel import (
    CALENDAR_VALIDATION_FIELDS,
    DVC_15MIN_FIELDS,
    DVC_HOURLY_FIELDS,
    ENERGY_SHEET_FIELDS,
    MAEQ_FIELDS,
    MAI_SHEET_FIELDS,
    MODULATION_FIELDS,
    SIGN_CONVENTION,
    VALIDATION_FIELDS,
    assign_hora_mes_to_aux_rows,
    assign_hora_mes_to_rows,
    build_modulation_table_from_factors,
    build_validation_rows,
    configure_workbook_recalc_on_open,
    load_energy_15min,
    load_mai_15min,
    safe_sheet_name,
    write_key_value_sheet,
    write_table,
)

METHODOLOGY_ID = "15min_contractual_cne_valoriza_luego_agrega"
METHODOLOGY_EXTENSION_ID = "calendario_operacional_v1"
ENERGY_TOLERANCE_MWH = Decimal("1e-6")
DVC_TOLERANCE_USD = Decimal("0.01")
SUMMARY_FIELDS = [
    "concesionaria_id",
    "concesionaria_nombre",
    "codigo_contrato_cne",
    "suministrador",
    "energia_equivalente_z2_mwh",
    "energia_equivalente_z3_mwh",
    "energia_equivalente_total_mwh",
    "dvc_z2_usd",
    "dvc_z3_usd",
    "dvc_total_usd",
    "bloques_incluidos",
    "nombres_cortos",
]


def _decimal(value: object) -> Decimal:
    return Decimal(str(value).strip().replace(",", "."))


def _summary_rows(
    grouped: dict[tuple[str, str, str, str], dict[str, Any]],
) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for key, item in sorted(grouped.items()):
        concession_id, concession_name, code, supplier = key
        energy_z2: Decimal = item["energy_z2"]
        energy_z3: Decimal = item["energy_z3"]
        dvc_z2: Decimal = item["dvc_z2"]
        dvc_z3: Decimal = item["dvc_z3"]
        output.append(
            {
                "concesionaria_id": concession_id,
                "concesionaria_nombre": concession_name,
                "codigo_contrato_cne": code,
                "suministrador": supplier,
                "energia_equivalente_z2_mwh": decimal_to_text(energy_z2),
                "energia_equivalente_z3_mwh": decimal_to_text(energy_z3),
                "energia_equivalente_total_mwh": decimal_to_text(energy_z2 + energy_z3),
                "dvc_z2_usd": decimal_to_text(dvc_z2),
                "dvc_z3_usd": decimal_to_text(dvc_z3),
                "dvc_total_usd": decimal_to_text(dvc_z2 + dvc_z3),
                "bloques_incluidos": ",".join(sorted(item["blocks"])),
                "nombres_cortos": ",".join(sorted(item["owners"])),
            }
        )
    return output


def _reconcile_detail(
    *,
    detail: dict[tuple[str, str, str], tuple[Decimal, Decimal]],
    aggregate_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    issues: list[str] = []
    total_detail_energy = sum((value[0] for value in detail.values()), Decimal("0"))
    total_detail_dvc = sum((value[1] for value in detail.values()), Decimal("0"))
    total_aggregate_energy = Decimal("0")
    total_aggregate_dvc = Decimal("0")
    observed_aggregate: set[tuple[str, str, str]] = set()
    max_energy_delta = Decimal("0")
    max_dvc_delta = Decimal("0")

    for row in aggregate_rows:
        key = (
            str(row["zona"]),
            str(row["intervalo_operacional"]),
            normalize_text(row["barra_punto_compra"]),
        )
        observed_aggregate.add(key)
        aggregate_energy = _decimal(row["energia_equivalente_mwh"])
        aggregate_dvc = _decimal(row["dvc_usd"])
        detail_energy, detail_dvc = detail.get(key, (Decimal("0"), Decimal("0")))
        energy_delta = detail_energy - aggregate_energy
        dvc_delta = detail_dvc - aggregate_dvc
        max_energy_delta = max(max_energy_delta, abs(energy_delta))
        max_dvc_delta = max(max_dvc_delta, abs(dvc_delta))
        total_aggregate_energy += aggregate_energy
        total_aggregate_dvc += aggregate_dvc
        if abs(energy_delta) > ENERGY_TOLERANCE_MWH or abs(dvc_delta) > DVC_TOLERANCE_USD:
            issues.append(
                f"{key}: energy_delta={decimal_to_text(energy_delta)}; "
                f"dvc_delta={decimal_to_text(dvc_delta)}"
            )

    detail_only = sorted(set(detail) - observed_aggregate)
    issues.extend(f"DETAIL_ONLY:{key}" for key in detail_only)
    total_energy_delta = total_detail_energy - total_aggregate_energy
    total_dvc_delta = total_detail_dvc - total_aggregate_dvc
    if abs(total_energy_delta) > ENERGY_TOLERANCE_MWH:
        issues.append(f"TOTAL_ENERGY_DELTA={decimal_to_text(total_energy_delta)}")
    if abs(total_dvc_delta) > DVC_TOLERANCE_USD:
        issues.append(f"TOTAL_DVC_DELTA={decimal_to_text(total_dvc_delta)}")

    return {
        "schema_version": "1.0.0",
        "status": "PASS" if not issues else "FAIL",
        "detail_energy_mwh": decimal_to_text(total_detail_energy),
        "aggregate_energy_mwh": decimal_to_text(total_aggregate_energy),
        "delta_energy_mwh": decimal_to_text(total_energy_delta),
        "detail_dvc_usd": decimal_to_text(total_detail_dvc),
        "aggregate_dvc_usd": decimal_to_text(total_aggregate_dvc),
        "delta_dvc_usd": decimal_to_text(total_dvc_delta),
        "max_interval_energy_delta_mwh": decimal_to_text(max_energy_delta),
        "max_interval_dvc_delta_usd": decimal_to_text(max_dvc_delta),
        "compared_aggregate_rows": len(aggregate_rows),
        "detail_keys": len(detail),
        "issues": issues,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--periodo", required=True)
    parser.add_argument("--config", default=None)
    parser.add_argument("--purchase-config", default=None)
    parser.add_argument("--contract-config", default=None)
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()
    configure_logging(args.log_level)

    period = parse_period(args.periodo)
    yyyymm = period.yyyymm
    yymm = period.yymm
    root = find_project_root(Path(__file__).resolve().parent)
    config_path = (
        Path(args.config).resolve()
        if args.config
        else (root / "config" / "dvc_report_excel.json").resolve()
    )
    purchase_config_path = (
        Path(args.purchase_config).resolve()
        if args.purchase_config
        else (root / "config" / "dvc_pto_compra.json").resolve()
    )
    contract_path = Path(args.contract_config).resolve() if args.contract_config else None
    project = load_project_configuration(root, contract_path=contract_path)
    cfg = load_json(config_path)
    purchase_cfg = load_json(purchase_config_path)
    calendar_path, calendar_cfg = load_calendar_config(root)
    expected_profile = (
        expected_profile_for_period(calendar_cfg, yyyymm) if calendar_cfg else None
    )

    paths = cfg.get("paths") or {}
    inp = cfg.get("input") or {}
    out = cfg.get("output") or {}
    processed = resolve_path(root, str(paths.get("processed_dir", "data/processed")))
    reports = resolve_path(root, str(paths.get("reports_dir", "reports")))
    domain = str(inp.get("domain_subdir", "dvc"))
    purchase_dir = processed / yyyymm / domain / str(
        inp.get("pto_compra_15min_stage_subdir", "pto_compra_15min")
    )
    ma_dir = processed / yyyymm / str(inp.get("ma_processed_domain_subdir", "ma")) / str(
        inp.get("ma_15min_stage_subdir", "mai_15min")
    )
    report_dir = reports / str(out.get("reports_domain_subdir", "dvc")) / yyyymm
    report_dir.mkdir(parents=True, exist_ok=True)
    delimiter = str(inp.get("delimiter", ";"))
    encoding = str(inp.get("encoding", "utf-8"))

    mai_paths = {
        ZoneId.Z2: ma_dir
        / str(
            inp.get("ma_15min_z2_filename_template", "mai_15min__z2__{yyyymm}.csv")
        ).format(yyyymm=yyyymm),
        ZoneId.Z3: ma_dir
        / str(
            inp.get("ma_15min_z3_filename_template", "mai_15min__z3__{yyyymm}.csv")
        ).format(yyyymm=yyyymm),
    }
    aggregate_energy_paths = {
        ZoneId.Z2: purchase_dir
        / str(
            inp.get(
                "energia_15min_z2_filename_template",
                "energia_pto_compra_15min__z2__{yyyymm}.csv",
            )
        ).format(yyyymm=yyyymm),
        ZoneId.Z3: purchase_dir
        / str(
            inp.get(
                "energia_15min_z3_filename_template",
                "energia_pto_compra_15min__z3__{yyyymm}.csv",
            )
        ).format(yyyymm=yyyymm),
    }
    contract_energy_paths = {
        ZoneId.Z2: purchase_dir
        / str(
            inp.get(
                "energia_contract_15min_z2_filename_template",
                "energia_pto_compra_cne_15min__z2__{yyyymm}.csv",
            )
        ).format(yyyymm=yyyymm),
        ZoneId.Z3: purchase_dir
        / str(
            inp.get(
                "energia_contract_15min_z3_filename_template",
                "energia_pto_compra_cne_15min__z3__{yyyymm}.csv",
            )
        ).format(yyyymm=yyyymm),
    }

    mai_maps: dict[ZoneId, dict[str, float]] = {}
    mai_rows: dict[ZoneId, list[dict[str, Any]]] = {}
    mai_intervals: dict[ZoneId, dict[str, dict[str, Any]]] = {}
    energy_rows: dict[ZoneId, list[dict[str, Any]]] = {}
    energy_excel: dict[ZoneId, list[dict[str, Any]]] = {}
    energy_intervals: dict[ZoneId, dict[str, dict[str, Any]]] = {}
    for zone in (ZoneId.Z2, ZoneId.Z3):
        ma_map, ma_excel, ma_interval = load_mai_15min(
            mai_paths[zone],
            zona=zone.value,
            delimiter=delimiter,
            encoding=encoding,
        )
        energy, energy_sheet, energy_interval = load_energy_15min(
            aggregate_energy_paths[zone],
            zona=zone.value,
            delimiter=delimiter,
            encoding=encoding,
        )
        mai_maps[zone] = ma_map
        mai_rows[zone] = ma_excel
        mai_intervals[zone] = ma_interval
        energy_rows[zone] = energy
        energy_excel[zone] = energy_sheet
        energy_intervals[zone] = energy_interval

    modulation_dataset = project.modulation_dataset(yyyymm)
    modulation_factors = project.modulation_factors(yyyymm)
    modulation_rows, norm_to_fm, norm_to_display = build_modulation_table_from_factors(
        modulation_factors
    )
    compiled: dict[tuple[str, str], CompiledModulation] = {}
    fm_po: dict[ZoneId, Decimal] = {}
    for zone in (ZoneId.Z2, ZoneId.Z3):
        offer_bar = project.offer_point(zone).modulation_bar_name
        offer_factor = _decimal(norm_to_fm[normalize_text(offer_bar)])
        fm_po[zone] = offer_factor
        zone_compiled = compile_modulations(
            modulation_by_normalized_bar=norm_to_fm,
            display_by_normalized_bar=norm_to_display,
            offer_factor=offer_factor,
            dvc_config=project.contract.dvc,
        )
        for normalized_bar, value in zone_compiled.items():
            compiled[(zone.value, normalized_bar)] = value

    mai_decimal = {
        (zone.value, interval): _decimal(value)
        for zone, values in mai_maps.items()
        for interval, value in values.items()
    }

    detail_path = report_dir / str(
        out.get("dvc_contract_15min_filename_template", "dvc_cne_15min__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    dvc_v2_accumulator = DvcV2Accumulator()
    summary_accumulator = ContractSummaryAccumulator()

    performance_cfg = cfg.get("performance") or {}
    progress_every_rows = int(performance_cfg.get("progress_every_rows", 100_000))
    validate_first_rows = int(performance_cfg.get("validate_first_rows", 32))
    validate_every_rows = int(performance_cfg.get("validate_every_rows", 100_000))
    io_buffer_bytes = int(performance_cfg.get("io_buffer_bytes", 16 * 1024 * 1024))
    batch_rows = int(performance_cfg.get("batch_rows", 16_384))
    requested_workers = int(performance_cfg.get("contractual_zone_workers", 2))
    worker_count = effective_worker_count(requested_workers, upper_bound=2)

    started = perf_counter()
    tasks: list[ContractualDvcZoneTask] = []
    temporary_details: dict[str, Path] = {}
    for zone in (ZoneId.Z2, ZoneId.Z3):
        temporary = detail_path.with_name(
            f".{detail_path.name}.{zone.value.lower()}.fragment.csv"
        )
        temporary.unlink(missing_ok=True)
        temporary_details[zone.value] = temporary
        tasks.append(
            ContractualDvcZoneTask(
                zone=zone.value,
                input_path=str(contract_energy_paths[zone]),
                detail_path=str(temporary),
                delimiter=delimiter,
                encoding=encoding,
                methodology=METHODOLOGY_ID,
                mai_by_zone_interval=mai_decimal,
                modulations_by_zone_bar=compiled,
                progress_every_rows=progress_every_rows,
                validate_first_rows=validate_first_rows,
                validate_every_rows=validate_every_rows,
                io_buffer_bytes=io_buffer_bytes,
                batch_rows=batch_rows,
            )
        )

    zone_results: list[ContractualDvcZoneResult] = []
    try:
        if worker_count == 1:
            zone_results = [run_contractual_dvc_zone(task) for task in tasks]
        else:
            with ProcessPoolExecutor(
                max_workers=worker_count,
                mp_context=get_context("spawn"),
            ) as executor:
                futures = [executor.submit(run_contractual_dvc_zone, task) for task in tasks]
                zone_results = [future.result() for future in futures]

        result_by_zone = {result.zone: result for result in zone_results}
        ordered_results = [result_by_zone[ZoneId.Z2.value], result_by_zone[ZoneId.Z3.value]]
        detail_write = concatenate_contractual_csv_atomic(
            detail_path,
            DVCContractIntervalV1,
            [Path(result.detail_path) for result in ordered_results],
            row_counts=[result.write_metrics.rows for result in ordered_results],
            delimiter=delimiter,
            encoding=encoding,
            io_buffer_bytes=io_buffer_bytes,
        )
        for result in ordered_results:
            dvc_v2_accumulator.merge(result.dvc_accumulator)
            summary_accumulator.merge(result.summary_accumulator)
    finally:
        for temporary in temporary_details.values():
            temporary.unlink(missing_ok=True)

    aggregate_models = dvc_v2_accumulator.rows()
    aggregate_rows_by_zone: dict[ZoneId, list[dict[str, Any]]] = {
        ZoneId.Z2: [],
        ZoneId.Z3: [],
    }
    for row in aggregate_models:
        aggregate_rows_by_zone[row.zona].append(row.to_csv_row())
    aggregate_rows = [
        *aggregate_rows_by_zone[ZoneId.Z2],
        *aggregate_rows_by_zone[ZoneId.Z3],
    ]

    reconciliation = _reconcile_detail(
        detail=dvc_v2_accumulator.totals_by_key(),
        aggregate_rows=aggregate_rows,
    )
    reconciliation["periodo"] = yyyymm
    if reconciliation["status"] != "PASS":
        raise ValueError(f"DVC contractual no concilia con v2: {reconciliation}")

    dvc_interval_path = report_dir / str(
        out.get("dvc_15min_filename_template", "dvc_15min__{yyyymm}.csv")
    ).format(yyyymm=yyyymm, yymm=yymm)
    write_csv(
        dvc_interval_path,
        DVC_15MIN_FIELDS,
        aggregate_rows,
        delimiter=delimiter,
        extrasaction="raise",
        atomic=True,
    )

    hourly_rows, maeq_rows, hourly_metrics = aggregate_dvc_hour_rows_fast(
        period=yyyymm,
        dvc_rows=aggregate_rows,
        dvc_config=project.contract.dvc,
        methodology=METHODOLOGY_ID,
    )
    dvc_hour_path = report_dir / str(
        out.get("dvc_hourly_filename_template", "dvc_horario__{yyyymm}.csv")
    ).format(yyyymm=yyyymm, yymm=yymm)
    write_csv(
        dvc_hour_path,
        DVC_HOURLY_FIELDS,
        hourly_rows,
        delimiter=delimiter,
        extrasaction="raise",
        atomic=True,
    )

    cne_summary = summary_accumulator.rows()
    cne_summary_csv = report_dir / str(
        out.get("dvc_contract_summary_csv_template", "dvc_cne_resumen__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)
    write_csv(
        cne_summary_csv,
        SUMMARY_FIELDS,
        cne_summary,
        delimiter=delimiter,
        extrasaction="raise",
        atomic=True,
    )
    cne_summary_json = report_dir / str(
        out.get("dvc_contract_summary_json_template", "dvc_cne_resumen__{yyyymm}.json")
    ).format(yyyymm=yyyymm)
    write_json_atomic(
        cne_summary_json,
        {
            "schema_version": "1.0.0",
            "periodo": yyyymm,
            "group_by": ["concesionaria", "codigo_contrato_cne", "suministrador"],
            "blocks_aggregated_only_in_final_summary": True,
            "rows": cne_summary,
        },
    )
    reconciliation_path = report_dir / str(
        out.get(
            "dvc_contract_reconciliation_template",
            "dvc_cne_conciliacion__{yyyymm}.json",
        )
    ).format(yyyymm=yyyymm)
    write_json_atomic(reconciliation_path, reconciliation)

    dvc_z2 = aggregate_rows_by_zone[ZoneId.Z2]
    dvc_z3 = aggregate_rows_by_zone[ZoneId.Z3]
    hour_mapping = assign_hora_mes_to_rows(aggregate_rows)
    assign_hora_mes_to_aux_rows(mai_rows[ZoneId.Z2], hour_mapping)
    assign_hora_mes_to_aux_rows(mai_rows[ZoneId.Z3], hour_mapping)
    assign_hora_mes_to_aux_rows(energy_excel[ZoneId.Z2], hour_mapping)
    assign_hora_mes_to_aux_rows(energy_excel[ZoneId.Z3], hour_mapping)

    calendar_metrics = [
        calendar_metrics_from_interval_rows(
            mai_intervals[ZoneId.Z2].values(),
            scope_name="MAi_15min_Z2",
            expected_profile=expected_profile,
        ),
        calendar_metrics_from_interval_rows(
            mai_intervals[ZoneId.Z3].values(),
            scope_name="MAi_15min_Z3",
            expected_profile=expected_profile,
        ),
        calendar_metrics_from_interval_rows(
            energy_intervals[ZoneId.Z2].values(),
            scope_name="Energia_15min_Z2",
            expected_profile=expected_profile,
        ),
        calendar_metrics_from_interval_rows(
            energy_intervals[ZoneId.Z3].values(),
            scope_name="Energia_15min_Z3",
            expected_profile=expected_profile,
        ),
        calendar_metrics_from_interval_rows(
            dvc_z2,
            scope_name="DVC_15min_Z2",
            expected_profile=expected_profile,
        ),
        calendar_metrics_from_interval_rows(
            dvc_z3,
            scope_name="DVC_15min_Z3",
            expected_profile=expected_profile,
        ),
    ]
    calendar_issues: list[dict[str, Any]] = []
    for metrics in calendar_metrics:
        calendar_issues.extend(metrics.get("validation_issues", []))
    raise_if_critical(calendar_issues)
    calendar_validation_rows = [
        calendar_validation_row(metrics) for metrics in calendar_metrics
    ]

    bars_needed = {
        str(row["barra_pto_compra"])
        for row in energy_rows[ZoneId.Z2] + energy_rows[ZoneId.Z3]
    }
    modulation_missing = sorted(
        bar for bar in bars_needed if normalize_text(bar) not in norm_to_fm
    )
    validation_rows = build_validation_rows(
        mai_z2_rows=mai_rows[ZoneId.Z2],
        mai_z3_rows=mai_rows[ZoneId.Z3],
        energy_z2_rows=energy_rows[ZoneId.Z2],
        energy_z3_rows=energy_rows[ZoneId.Z3],
        dvc_15min_z2_rows=dvc_z2,
        dvc_15min_z3_rows=dvc_z3,
        hourly_metrics=hourly_metrics,
        modulation_missing=modulation_missing,
        calendar_metrics=calendar_metrics,
    )
    validation_rows.append(
        {
            "categoria": "trazabilidad_contractual",
            "validacion": "DVC CNE → DVC v2",
            "resultado": reconciliation["status"],
            "detalle": (
                f"delta_energy_mwh={reconciliation['delta_energy_mwh']}; "
                f"delta_dvc_usd={reconciliation['delta_dvc_usd']}"
            ),
        }
    )

    summary = {
        "created_at_utc": utc_now_iso(),
        "yyyymm": yyyymm,
        "yymm": yymm,
        "contract_id": project.contract.contract_id,
        "methodology": {
            "metodologia_calculo": METHODOLOGY_ID,
            "methodology_extension_id": METHODOLOGY_EXTENSION_ID,
            "granularidad_fuente": "15min_contractual_cne",
            "granularidad_calculo": "15min_contractual_cne",
            "granularidad_reporte": "1h_operacional",
            "primary_interval_key": "intervalo_operacional",
            "hourly_group_key": ["fecha_operacional", "hora_operacional"],
            "regla_valorizacion": (
                "DVC_CNE_15min = MAi_15min(zona,intervalo) * "
                "energia_equivalente_CNE_15min"
            ),
            "regla_consolidacion": (
                "el detalle CNE se valoriza primero; los bloques A/B/C y el total se "
                "suman únicamente después"
            ),
            "contractual_identity_preserved_until_dvc": True,
            "aggregate_v2_derivation": "sum_after_contractual_dvc_valuation",
            "performance": {
                "valuation_engine": "contractual_cne_positional_decimal_parallel_v3",
                "validate_first_rows": 32,
                "validate_every_rows": validate_every_rows,
                "zone_workers": worker_count,
            },
            "sign_convention": {
                **SIGN_CONVENTION,
                "kwh_per_mwh": str(project.contract.dvc.kwh_per_mwh),
                "withdrawal_sign_multiplier": str(
                    project.contract.dvc.withdrawal_sign_multiplier
                ),
                "source": project.contract_path.as_posix(),
            },
        },
        "schemas": {
            "dvc_interval": DVCIntervalV2.schema_id,
            "dvc_hour": DVCHourV2.schema_id,
            "dvc_contract_interval": DVCContractIntervalV1.schema_id,
        },
        "metrics": {
            "dvc_15min_rows_total": len(aggregate_rows),
            "dvc_15min_rows_z2": len(dvc_z2),
            "dvc_15min_rows_z3": len(dvc_z3),
            "dvc_contract_rows": detail_write.rows,
            "cne_summary_rows": len(cne_summary),
            "hours": len(hourly_rows),
            "energia_eq_z2_mwh": hourly_metrics["energia_eq_z2_mwh"],
            "energia_eq_z3_mwh": hourly_metrics["energia_eq_z3_mwh"],
            "energia_eq_total_mwh": hourly_metrics["energia_eq_total_mwh"],
            "DVC_zona2_usd": hourly_metrics["dvc_z2_usd"],
            "DVC_zona3_usd": hourly_metrics["dvc_z3_usd"],
            "DVC_total_usd": hourly_metrics["dvc_total_usd"],
            "zero_energy_hours_z2": hourly_metrics["zero_energy_hours_z2"],
            "zero_energy_hours_z3": hourly_metrics["zero_energy_hours_z3"],
            "fmPO_Z2": float(fm_po[ZoneId.Z2]),
            "fmPO_Z3": float(fm_po[ZoneId.Z3]),
            "operational_hours_observed": len(hour_mapping),
            "operational_intervals_z2": calendar_metrics[4][
                "unique_operational_15min_intervals"
            ],
            "operational_intervals_z3": calendar_metrics[5][
                "unique_operational_15min_intervals"
            ],
            "day_hour_distribution_z2": calendar_metrics[4]["day_hour_distribution"],
            "day_hour_distribution_z3": calendar_metrics[5]["day_hour_distribution"],
        },
        "operational_calendar": {
            "calendar_config": str(calendar_path) if calendar_path else None,
            "expected_month_profile": expected_profile,
            "metrics": calendar_metrics,
        },
        "references": {
            "contract_config": str(project.contract_path),
            "modulation": {
                "dataset_id": modulation_dataset.dataset_id,
                "source_document": modulation_dataset.source_document,
                "effective_from": modulation_dataset.effective_from.isoformat(),
                "effective_to": (
                    modulation_dataset.effective_to.isoformat()
                    if modulation_dataset.effective_to is not None
                    else None
                ),
                "path": modulation_dataset.path,
                "sha256": modulation_dataset.sha256,
            },
        },
    }
    summary_path = report_dir / str(
        out.get("summary_filename_template", "dvc_resumen__{yyyymm}.json")
    ).format(yyyymm=yyyymm, yymm=yymm)
    write_json_atomic(summary_path, summary)

    sheet_names_cfg = out.get("sheet_names") or {}
    sheet_names = {
        "summary": sheet_names_cfg.get("summary", "Resumen_DVC"),
        "dvc_hourly": sheet_names_cfg.get("dvc_hourly", "DVC_Horario"),
        "maeq_hourly": sheet_names_cfg.get("maeq_hourly", "MAeq_Horario"),
        "dvc_15min_z2": sheet_names_cfg.get("dvc_15min_z2", "DVC_15min_Z2"),
        "dvc_15min_z3": sheet_names_cfg.get("dvc_15min_z3", "DVC_15min_Z3"),
        "energy_15min_z2": sheet_names_cfg.get("energy_15min_z2", "Energia_15min_Z2"),
        "energy_15min_z3": sheet_names_cfg.get("energy_15min_z3", "Energia_15min_Z3"),
        "mai_15min_z2": sheet_names_cfg.get("mai_15min_z2", "MAi_15min_Z2"),
        "mai_15min_z3": sheet_names_cfg.get("mai_15min_z3", "MAi_15min_Z3"),
        "modulation": sheet_names_cfg.get("modulation", "Modulacion"),
        "validations": sheet_names_cfg.get("validations", "Validaciones"),
        "calendar_validations": sheet_names_cfg.get(
            "calendar_validations", "Valid_Calendario"
        ),
        "cne_summary": sheet_names_cfg.get("dvc_contract_summary", "DVC_CNE_Resumen"),
    }
    wb = Workbook(write_only=True)
    configure_workbook_recalc_on_open(wb)
    ws_summary = wb.create_sheet(safe_sheet_name(sheet_names["summary"]))
    write_key_value_sheet(
        ws_summary,
        "Resumen DVC",
        [
            ("Periodo", yyyymm),
            ("Metodología cálculo", METHODOLOGY_ID),
            ("Horas operacionales observadas", summary["metrics"]["operational_hours_observed"]),
            ("DVC zona 2 [US$]", summary["metrics"]["DVC_zona2_usd"]),
            ("DVC zona 3 [US$]", summary["metrics"]["DVC_zona3_usd"]),
            ("DVC total [US$]", summary["metrics"]["DVC_total_usd"]),
            ("Energía equivalente Z2 [MWh]", summary["metrics"]["energia_eq_z2_mwh"]),
            ("Energía equivalente Z3 [MWh]", summary["metrics"]["energia_eq_z3_mwh"]),
            ("Energía equivalente total [MWh]", summary["metrics"]["energia_eq_total_mwh"]),
            ("fmPO Z2", summary["metrics"]["fmPO_Z2"]),
            ("fmPO Z3", summary["metrics"]["fmPO_Z3"]),
        ],
    )
    write_table(
        wb.create_sheet(safe_sheet_name(sheet_names["cne_summary"])),
        SUMMARY_FIELDS,
        cne_summary,
    )
    write_table(
        wb.create_sheet(safe_sheet_name(sheet_names["dvc_hourly"])),
        DVC_HOURLY_FIELDS,
        hourly_rows,
    )
    write_table(
        wb.create_sheet(safe_sheet_name(sheet_names["maeq_hourly"])),
        MAEQ_FIELDS,
        maeq_rows,
    )
    write_table(
        wb.create_sheet(safe_sheet_name(sheet_names["dvc_15min_z2"])),
        DVC_15MIN_FIELDS,
        dvc_z2,
    )
    write_table(
        wb.create_sheet(safe_sheet_name(sheet_names["dvc_15min_z3"])),
        DVC_15MIN_FIELDS,
        dvc_z3,
    )
    write_table(
        wb.create_sheet(safe_sheet_name(sheet_names["energy_15min_z2"])),
        ENERGY_SHEET_FIELDS,
        energy_excel[ZoneId.Z2],
    )
    write_table(
        wb.create_sheet(safe_sheet_name(sheet_names["energy_15min_z3"])),
        ENERGY_SHEET_FIELDS,
        energy_excel[ZoneId.Z3],
    )
    write_table(
        wb.create_sheet(safe_sheet_name(sheet_names["mai_15min_z2"])),
        MAI_SHEET_FIELDS,
        mai_rows[ZoneId.Z2],
    )
    write_table(
        wb.create_sheet(safe_sheet_name(sheet_names["mai_15min_z3"])),
        MAI_SHEET_FIELDS,
        mai_rows[ZoneId.Z3],
    )
    write_table(
        wb.create_sheet(safe_sheet_name(sheet_names["modulation"])),
        MODULATION_FIELDS,
        modulation_rows,
    )
    write_table(
        wb.create_sheet(safe_sheet_name(sheet_names["validations"])),
        VALIDATION_FIELDS,
        validation_rows,
    )
    write_table(
        wb.create_sheet(safe_sheet_name(sheet_names["calendar_validations"])),
        CALENDAR_VALIDATION_FIELDS,
        calendar_validation_rows,
    )
    workbook_path = report_dir / str(
        out.get("workbook_filename_template", "DVC_Licitacion2025_02__{yyyymm}.xlsx")
    ).format(yyyymm=yyyymm, yymm=yymm)
    save_workbook_atomic(wb, workbook_path)

    child_peak = max((result.peak_rss_bytes for result in zone_results), default=0)
    peak = max(peak_rss_bytes(), child_peak)
    elapsed = max(perf_counter() - started, 1e-9)
    contract_manifest_path = report_dir / str(
        out.get("dvc_contract_manifest_template", "dvc_cne__{yyyymm}__manifest.json")
    ).format(yyyymm=yyyymm)
    standard_manifest_path = report_dir / str(
        out.get(
            "manifest_filename_template",
            "DVC_Licitacion2025_02__{yyyymm}__manifest.json",
        )
    ).format(yyyymm=yyyymm, yymm=yymm)
    manifest = {
        "created_at_utc": utc_now_iso(),
        "yyyymm": yyyymm,
        "yymm": yymm,
        "methodology": summary["methodology"],
        "inputs": {
            "config": str(config_path),
            "calendar_config": str(calendar_path) if calendar_path else None,
            "contract_energy_z2": str(contract_energy_paths[ZoneId.Z2]),
            "contract_energy_z3": str(contract_energy_paths[ZoneId.Z3]),
            "aggregate_energy_z2": str(aggregate_energy_paths[ZoneId.Z2]),
            "aggregate_energy_z3": str(aggregate_energy_paths[ZoneId.Z3]),
            "mai_15min_z2": str(mai_paths[ZoneId.Z2]),
            "mai_15min_z3": str(mai_paths[ZoneId.Z3]),
            "contract_config": str(project.contract_path),
            "modulation_registry": str(project.modulation_registry_path),
            "modulation_dataset": modulation_dataset.path,
        },
        "outputs": {
            "workbook": str(workbook_path),
            "dvc_15min_csv": str(dvc_interval_path),
            "dvc_horario_csv": str(dvc_hour_path),
            "summary_json": str(summary_path),
            "dvc_contract_15min": str(detail_path),
            "dvc_contract_summary_csv": str(cne_summary_csv),
            "dvc_contract_summary_json": str(cne_summary_json),
            "dvc_contract_reconciliation": str(reconciliation_path),
            "manifest": str(standard_manifest_path),
        },
        "schema": {
            "dvc_interval": {"schema_id": DVCIntervalV2.schema_id},
            "dvc_hour": {"schema_id": DVCHourV2.schema_id},
            "dvc_contract_interval": {"schema_id": DVCContractIntervalV1.schema_id},
            "dvc_15min_fields": DVC_15MIN_FIELDS,
            "dvc_hourly_fields": DVC_HOURLY_FIELDS,
            "maeq_fields": MAEQ_FIELDS,
            "calendar_validation_fields": CALENDAR_VALIDATION_FIELDS,
        },
        "metrics": {
            **summary["metrics"],
            "elapsed_seconds_contractual_dvc": elapsed,
            "peak_memory_bytes_rss": peak,
            "contractual_zone_workers": worker_count,
            "contractual_zone_metrics": {
                result.zone: {
                    "rows": result.fast_metrics.rows_input,
                    "elapsed_seconds": result.fast_metrics.elapsed_seconds,
                    "rows_per_second": result.fast_metrics.rows_per_second,
                    "detail_write_seconds": result.write_metrics.elapsed_seconds,
                    "peak_rss_bytes": result.peak_rss_bytes,
                }
                for result in zone_results
            },
            "contract_detail_size_bytes": detail_write.size_bytes,
            "contract_detail_write_seconds": detail_write.elapsed_seconds,
            "contract_detail_rows_per_second": detail_write.rows_per_second,
            "contract_input_rows_z2": result_by_zone[ZoneId.Z2.value].fast_metrics.rows_input,
            "contract_input_rows_z3": result_by_zone[ZoneId.Z3.value].fast_metrics.rows_input,
            "contract_valuation_seconds_z2": result_by_zone[ZoneId.Z2.value].fast_metrics.elapsed_seconds,
            "contract_valuation_seconds_z3": result_by_zone[ZoneId.Z3.value].fast_metrics.elapsed_seconds,
        },
        "operational_calendar": summary["operational_calendar"],
        "references": summary["references"],
        "validations": validation_rows,
        "calendar_validations": calendar_validation_rows,
        "reconciliation": reconciliation,
        "hashes": {
            "dvc_15min_csv": sha256_file(dvc_interval_path),
            "dvc_horario_csv": sha256_file(dvc_hour_path),
            "summary_json": sha256_file(summary_path),
            "dvc_contract_15min": sha256_file(detail_path),
            "dvc_contract_summary_csv": sha256_file(cne_summary_csv),
            "dvc_contract_summary_json": sha256_file(cne_summary_json),
            "dvc_contract_reconciliation": sha256_file(reconciliation_path),
        },
    }
    write_json_atomic(contract_manifest_path, manifest)
    write_json_atomic(standard_manifest_path, manifest)
    print(f"DVC CNE PASS · periodo={yyyymm}")
    print(f"DVC total US$: {hourly_metrics['dvc_total_usd']}")
    print(f"Energía equivalente MWh: {hourly_metrics['energia_eq_total_mwh']}")
    print(f"Peak RSS MiB: {peak / 1024 / 1024:.1f}")


if __name__ == "__main__":
    main()
