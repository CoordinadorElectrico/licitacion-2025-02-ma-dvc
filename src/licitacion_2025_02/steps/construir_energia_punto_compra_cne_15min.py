#!/usr/bin/env python3
"""Rutea energía CNE por FR/pérdidas y deriva el artefacto agregado v2."""

from __future__ import annotations

import argparse
import json
import multiprocessing
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from typing import Any

from licitacion_2025_02.application.project_configuration import (
    ProjectConfiguration,
    load_project_configuration,
)
from licitacion_2025_02.application.purchase_point_routing import (
    CompiledPurchaseRoute,
    compile_purchase_route,
)
from licitacion_2025_02.application.run_context import utc_now_iso
from licitacion_2025_02.domain.artifacts import EnergiaPuntoCompraIntervalV2
from licitacion_2025_02.domain.contract import ZoneId
from licitacion_2025_02.domain.contractual_artifacts import (
    AssignedWithdrawalContractV1,
    PurchasePointContractEnergyV1,
)
from licitacion_2025_02.domain.errors import DataContractError
from licitacion_2025_02.domain.period import parse_period
from licitacion_2025_02.infrastructure.artifact_io import write_artifact_rows_atomic
from licitacion_2025_02.infrastructure.config import load_json
from licitacion_2025_02.infrastructure.contractual_fast_io import (
    open_contractual_rows,
    write_contractual_rows_atomic,
)
from licitacion_2025_02.infrastructure.contractual_dense_aggregate import (
    DenseIntervalMeta,
    DensePurchaseContractAggregator,
    DensePurchaseStatic,
)
from licitacion_2025_02.infrastructure.contractual_sqlite_aggregate import (
    scaled_energy,
    unscaled_energy,
)
from licitacion_2025_02.infrastructure.hashing import sha256_file
from licitacion_2025_02.infrastructure.logging import configure_logging
from licitacion_2025_02.infrastructure.paths import find_project_root, resolve_path
from licitacion_2025_02.infrastructure.process_memory import (
    effective_worker_count,
    peak_rss_bytes,
)
from licitacion_2025_02.steps.construir_energia_punto_compra_15min import (
    cge_restriction_applies,
    load_barra_dict,
    load_factor_perdidas,
    load_fr_normalized,
    load_puntos_compra_validos,
    load_restricciones_cge,
    normalize_barra,
    normalize_tension,
)

EPS = Decimal("1e-9")
PROJECTION_TOLERANCE_KWH = Decimal("1e-6")


@dataclass(frozen=True, slots=True)
class _ZoneTask:
    zone: ZoneId
    input_path: Path
    detail_path: Path
    aggregate_path: Path
    barra_dict: dict[tuple[str, str], str]
    fr_map: dict[str, dict[str, Any]]
    valid_purchase_points: set[str]
    cge_restrictions: dict[str, set[str]]
    losses: dict[str, float]
    project: ProjectConfiguration
    delimiter: str
    encoding: str
    progress_every_rows: int
    validate_first_rows: int
    validate_every_rows: int
    io_buffer_bytes: int
    batch_rows: int


def _csv_bool_text(value: str) -> str:
    normalized = value.strip().casefold()
    if normalized in {"1", "true", "si", "sí", "yes"}:
        return "true"
    if normalized in {"", "0", "false", "no"}:
        return "false"
    raise DataContractError(f"Booleano contractual inválido: {value!r}.")


def _route_for_values(
    *,
    bar: str,
    tension: str,
    method: str,
    zone: ZoneId,
    barra_dict: dict[tuple[str, str], str],
    fr_map: dict[str, dict[str, Any]],
    valid_purchase_points: set[str],
    cge_restrictions: dict[str, set[str]],
    losses: dict[str, float],
    route_cache: dict[tuple[str, str, str], CompiledPurchaseRoute],
    project: ProjectConfiguration,
) -> CompiledPurchaseRoute:
    raw_key = (bar, tension, method)
    cached = route_cache.get(raw_key)
    if cached is not None:
        return cached

    dict_key = (normalize_barra(bar), normalize_tension(tension))
    barra_fr = barra_dict.get(dict_key)
    if not barra_fr:
        raise ValueError(f"Sin diccionario barra→FR para {dict_key}.")
    fr_record = fr_map.get(barra_fr)
    if fr_record is None:
        raise ValueError(f"Sin factores FR para {barra_fr}.")
    sistema = str(fr_record["sistema"]).strip()
    if sistema not in losses:
        raise ValueError(f"Sin factor de pérdidas para sistema {sistema}.")

    entries = tuple(
        (str(point).strip(), str(factor))
        for point, factor in fr_record["entries"]
        if str(point).strip()
    )
    invalid_points = sorted(
        point for point, _factor in entries if point not in valid_purchase_points
    )
    if invalid_points:
        raise ValueError(f"Puntos de compra fuera de catálogo: {invalid_points}.")
    if not entries:
        raise ValueError(f"Sin entradas FR válidas para {barra_fr}.")

    allowed = None
    if cge_restriction_applies(method):
        allowed = cge_restrictions.get(zone.value, set())
        if not allowed:
            raise ValueError(f"Sin restricciones CGE para {zone.value}.")

    route = compile_purchase_route(
        reference_factors=entries,
        loss_factor=str(losses[sistema]),
        allowed_purchase_points=allowed,
        dvc_config=project.contract.dvc,
    )
    route_cache[raw_key] = route
    return route


def _run_zone(
    *,
    zone: ZoneId,
    input_path: Path,
    detail_path: Path,
    aggregate_path: Path,
    barra_dict: dict[tuple[str, str], str],
    fr_map: dict[str, dict[str, Any]],
    valid_purchase_points: set[str],
    cge_restrictions: dict[str, set[str]],
    losses: dict[str, float],
    project: ProjectConfiguration,
    delimiter: str,
    encoding: str,
    progress_every_rows: int,
    validate_first_rows: int,
    validate_every_rows: int,
    io_buffer_bytes: int,
    batch_rows: int,
) -> dict[str, Any]:
    route_cache: dict[tuple[str, str, str], CompiledPurchaseRoute] = {}
    compiled_plan_cache: dict[tuple[str, ...], tuple[tuple[int, int, Decimal], ...]] = {}
    interval_slot_cache: dict[str, int] = {}
    input_rows = 0
    input_energy = Decimal("0")
    routed_energy = Decimal("0")
    previous_source: tuple[str, ...] | None = None
    last_plan_key: tuple[str, ...] | None = None
    last_plan: tuple[tuple[int, int, Decimal], ...] = ()
    started = perf_counter()
    aggregator = DensePurchaseContractAggregator(zone=zone.value)

    with open_contractual_rows(
        input_path,
        AssignedWithdrawalContractV1,
        delimiter=delimiter,
        encoding=encoding,
        io_buffer_bytes=io_buffer_bytes,
        validate_first_rows=validate_first_rows,
        validate_every_rows=validate_every_rows,
    ) as (layout, rows):
        idx = layout.index
        i_period = idx("periodo")
        i_date = idx("fecha_operacional")
        i_hour = idx("hora_operacional")
        i_quarter = idx("cuarto_hora")
        i_month_hour = idx("hora_mes_operacional")
        i_interval = idx("intervalo_operacional")
        i_timestamp = idx("timestamp_referencia")
        i_ambiguous = idx("timestamp_referencia_ambigua")
        i_zone = idx("zona")
        i_bar = idx("nombre_barra_retiro")
        i_tension = idx("tension_retiro_kv")
        i_key = idx("clave")
        i_owner = idx("nombre_corto")
        i_method = idx("metodo_asignacion")
        i_participation = idx("participacion_contractual")
        i_energy = idx("energia_asignada_contractual_kwh")
        i_concession = idx("concesionaria_id")
        i_concession_name = idx("concesionaria_nombre")
        i_distributor = idx("distribuidora_id")
        i_group = idx("grupo_balance_id")
        i_group_source = idx("grupo_balance_fuente")
        i_block = idx("bloque_id")
        i_code = idx("codigo_contrato_cne")
        i_supplier = idx("suministrador_id")
        i_supplier_name = idx("suministrador_nombre_fuente")

        for row_number, row in enumerate(rows, start=2):
            if row[i_zone].upper() != zone.value:
                raise DataContractError(
                    f"Fila {row_number} en zona incorrecta: {row[i_zone]!r}; "
                    f"esperada={zone.value}."
                )

            interval = row[i_interval]
            interval_slot = interval_slot_cache.get(interval)
            if interval_slot is None:
                interval_slot = aggregator.register_interval(
                    DenseIntervalMeta(
                        periodo=row[i_period],
                        fecha_operacional=row[i_date],
                        hora_operacional=int(row[i_hour]),
                        cuarto_hora=int(row[i_quarter]),
                        hora_mes_operacional=int(row[i_month_hour]),
                        intervalo_operacional=interval,
                        timestamp_referencia=row[i_timestamp],
                        timestamp_referencia_ambigua=_csv_bool_text(row[i_ambiguous]),
                    )
                )
                interval_slot_cache[interval] = interval_slot

            bar = row[i_bar]
            tension = row[i_tension]
            owner = row[i_owner]
            method = row[i_method]
            source_key = (interval, bar, tension, row[i_key], owner)
            first_contract_for_source = source_key != previous_source
            previous_source = source_key

            static_values = (
                owner,
                row[i_concession],
                row[i_concession_name],
                row[i_distributor],
                row[i_group],
                row[i_group_source],
                row[i_block],
                method,
                row[i_code],
                row[i_supplier],
                row[i_supplier_name],
                row[i_participation],
            )
            plan_key = (bar, tension, *static_values)
            if plan_key == last_plan_key:
                compiled_plan = last_plan
            else:
                compiled_plan = compiled_plan_cache.get(plan_key, ())
                if not compiled_plan:
                    route = _route_for_values(
                        bar=bar,
                        tension=tension,
                        method=method,
                        zone=zone,
                        barra_dict=barra_dict,
                        fr_map=fr_map,
                        valid_purchase_points=valid_purchase_points,
                        cge_restrictions=cge_restrictions,
                        losses=losses,
                        route_cache=route_cache,
                        project=project,
                    )
                    compiled_rows: list[tuple[int, int, Decimal]] = []
                    for point in route.points:
                        combo_id, purchase_id = aggregator.compile_destination(
                            DensePurchaseStatic(
                                barra_punto_compra=point.purchase_point,
                                nombre_corto=static_values[0],
                                concesionaria_id=static_values[1],
                                concesionaria_nombre=static_values[2],
                                distribuidora_id=static_values[3],
                                grupo_balance_id=static_values[4],
                                grupo_balance_fuente=static_values[5],
                                bloque_id=static_values[6],
                                metodo_asignacion=static_values[7],
                                codigo_contrato_cne=static_values[8],
                                suministrador_id=static_values[9],
                                suministrador_nombre_fuente=static_values[10],
                                participacion_contractual=static_values[11],
                            )
                        )
                        compiled_rows.append(
                            (combo_id, purchase_id, point.total_multiplier)
                        )
                    compiled_plan = tuple(compiled_rows)
                    compiled_plan_cache[plan_key] = compiled_plan
                last_plan_key = plan_key
                last_plan = compiled_plan

            try:
                contractual_energy = Decimal(row[i_energy])
            except Exception as exc:
                raise DataContractError(
                    f"energía contractual inválida en fila {row_number}: {row[i_energy]!r}."
                ) from exc
            input_rows += 1
            input_energy += contractual_energy

            for combination_id, purchase_id, multiplier in compiled_plan:
                routed = contractual_energy * multiplier
                routed_energy += routed
                aggregator.add_scaled_contribution(
                    interval_slot=interval_slot,
                    combo_id=combination_id,
                    purchase_id=purchase_id,
                    scaled=scaled_energy(routed),
                    first_contract_for_source=first_contract_for_source,
                )

            if progress_every_rows > 0 and input_rows % progress_every_rows == 0:
                elapsed = max(perf_counter() - started, 1e-9)
                print(
                    f"{zone.value} progreso punto compra CNE | "
                    f"filas={input_rows:,} | velocidad={input_rows / elapsed:,.0f} filas/s | "
                    f"transcurrido={elapsed / 60:.1f} min",
                    flush=True,
                )

    aggregation_metrics = aggregator.metrics()
    detail_write = write_contractual_rows_atomic(
        detail_path,
        PurchasePointContractEnergyV1,
        aggregator.iter_detail_rows(),
        delimiter=delimiter,
        io_buffer_bytes=io_buffer_bytes,
        batch_rows=batch_rows,
        validate_first_rows=validate_first_rows,
        validate_every_rows=validate_every_rows,
    )
    aggregate_write = write_artifact_rows_atomic(
        aggregate_path,
        EnergiaPuntoCompraIntervalV2,
        aggregator.iter_aggregate_rows(),
        delimiter=delimiter,
        io_buffer_bytes=io_buffer_bytes,
        batch_rows=batch_rows,
        validate_first_rows=validate_first_rows,
        validate_every_rows=validate_every_rows,
    )

    detail_purchase_total = unscaled_energy(aggregation_metrics.detail_energy_scaled)
    aggregate_total = unscaled_energy(aggregator.aggregate_energy_scaled())
    delta = detail_purchase_total - aggregate_total
    if abs(delta) > PROJECTION_TOLERANCE_KWH:
        raise ValueError(
            f"Detalle CNE no concilia con proyección v2 {zone.value}: delta={delta} kWh."
        )

    elapsed = max(perf_counter() - started, 1e-9)
    return {
        "rows_input_contractual": input_rows,
        "raw_route_contributions": aggregation_metrics.raw_route_contributions,
        "rows_output_contractual": detail_write.rows,
        "contractual_aggregation_ratio": (
            aggregation_metrics.raw_route_contributions / detail_write.rows
            if detail_write.rows
            else 0.0
        ),
        "rows_output_v2": aggregate_write.rows,
        "compiled_routes": len(route_cache),
        "compiled_contract_routes": len(compiled_plan_cache),
        "purchase_points": aggregation_metrics.purchase_points,
        "operational_intervals": aggregation_metrics.operational_intervals,
        "contractual_combinations": aggregation_metrics.static_combinations,
        "input_contract_energy_kwh": str(input_energy),
        "routed_contract_energy_before_aggregation_kwh": str(routed_energy),
        "purchase_contract_energy_kwh": str(detail_purchase_total),
        "purchase_v2_energy_kwh": str(aggregate_total),
        "projection_delta_kwh": str(delta),
        "segundos_procesamiento": elapsed,
        "filas_por_segundo": input_rows / elapsed if input_rows else 0.0,
        "detail_write_seconds": detail_write.elapsed_seconds,
        "detail_size_bytes": detail_write.size_bytes,
        "dense_energy_bytes": aggregation_metrics.dense_energy_bytes,
        "dense_count_bytes": aggregation_metrics.dense_count_bytes,
        "aggregate_size_bytes": aggregate_path.stat().st_size,
    }

def _run_zone_task(task: _ZoneTask) -> tuple[str, dict[str, Any], str, str]:
    """Ejecuta una zona en proceso aislado; la salida conserva orden por zona."""

    metrics = _run_zone(
        zone=task.zone,
        input_path=task.input_path,
        detail_path=task.detail_path,
        aggregate_path=task.aggregate_path,
        barra_dict=task.barra_dict,
        fr_map=task.fr_map,
        valid_purchase_points=task.valid_purchase_points,
        cge_restrictions=task.cge_restrictions,
        losses=task.losses,
        project=task.project,
        delimiter=task.delimiter,
        encoding=task.encoding,
        progress_every_rows=task.progress_every_rows,
        validate_first_rows=task.validate_first_rows,
        validate_every_rows=task.validate_every_rows,
        io_buffer_bytes=task.io_buffer_bytes,
        batch_rows=task.batch_rows,
    )
    return (
        task.zone.value,
        metrics,
        str(task.detail_path),
        str(task.aggregate_path),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--periodo", required=True)
    parser.add_argument("--config", default=None)
    parser.add_argument("--transform-config", default=None)
    parser.add_argument("--contract-config", default=None)
    parser.add_argument("--log-level", default="INFO")
    args = parser.parse_args()
    configure_logging(args.log_level)

    period = parse_period(args.periodo)
    yyyymm = period.yyyymm
    semester_id = period.semester_id
    year = str(period.year)
    root = find_project_root(Path(__file__).resolve().parent)
    config_path = (
        Path(args.config).resolve()
        if args.config
        else (root / "config" / "dvc_pto_compra.json").resolve()
    )
    transform_path = (
        Path(args.transform_config).resolve()
        if args.transform_config
        else (root / "config" / "dvc_transform_retiros.json").resolve()
    )
    contract_path = Path(args.contract_config).resolve() if args.contract_config else None
    project = load_project_configuration(root, contract_path=contract_path)
    cfg = load_json(config_path)
    transform_cfg = load_json(transform_path)

    paths = cfg.get("paths") or {}
    inp = cfg.get("input") or {}
    out = cfg.get("output") or {}
    performance = cfg.get("performance") or {}
    transform_out = transform_cfg.get("output") or {}
    processed = resolve_path(root, str(paths.get("processed_dir", "data/processed")))
    staging = resolve_path(root, str(paths.get("staging_dir", "data/staging")))
    semester_root = resolve_path(
        root, str(paths.get("inputs_semester_dir", "inputs/semester"))
    )
    annual_root = resolve_path(root, str(paths.get("inputs_annual_dir", "inputs/annual")))
    domain = str(inp.get("domain_subdir", "dvc"))
    delimiter = str(inp.get("delimiter", ";"))
    encoding = str(inp.get("encoding", "utf-8"))

    assigned_dir = processed / yyyymm / domain / str(
        transform_out.get(
            "stage_subdir_retiros_asignados_15min", "retiros_asignados_15min"
        )
    )
    purchase_dir = processed / yyyymm / domain / str(
        out.get("pto_compra_15min_stage_subdir", "pto_compra_15min")
    )
    purchase_dir.mkdir(parents=True, exist_ok=True)

    semester_dvc = str(inp.get("semester_dvc_subdir", "dvc"))
    barra_dict_path = (
        semester_root
        / semester_id
        / semester_dvc
        / "diccionario_barras_retiro"
        / str(
            inp.get(
                "barra_dict_filename_template",
                "diccionario_barras_retiro_fr__{semester_id}.csv",
            )
        ).format(semester_id=semester_id)
    )
    purchase_points_path = (
        semester_root
        / semester_id
        / semester_dvc
        / "puntos_compra"
        / str(
            inp.get(
                "puntos_compra_filename_template",
                "puntos_compra_licitacion_2025_02__{semester_id}.csv",
            )
        ).format(semester_id=semester_id)
    )
    annual_dvc = str(inp.get("annual_dvc_subdir", "dvc"))
    restrictions_path = (
        annual_root
        / year
        / annual_dvc
        / "restricciones_cge"
        / str(
            inp.get(
                "restricciones_cge_filename_template",
                "restricciones_puntos_compra_cge__{year}.csv",
            )
        ).format(year=year)
    )
    reference_dir = staging / yyyymm / "dvc" / str(
        out.get("reference_stage_subdir", "reference")
    )
    fr_path = reference_dir / str(
        out.get(
            "fr_normalized_filename_template", "fr_normalizados__{semester_id}.csv"
        )
    ).format(semester_id=semester_id)
    losses_path = reference_dir / str(
        out.get("perdidas_filename_template", "factores_perdidas__{yyyymm}.csv")
    ).format(yyyymm=yyyymm)

    barra_dict = load_barra_dict(barra_dict_path, delimiter=delimiter, encoding=encoding)
    fr_map = load_fr_normalized(fr_path, delimiter=delimiter, encoding=encoding)
    valid_points = load_puntos_compra_validos(
        purchase_points_path, delimiter=delimiter, encoding=encoding
    )
    restrictions = load_restricciones_cge(
        restrictions_path, delimiter=delimiter, encoding=encoding
    )
    losses = load_factor_perdidas(losses_path, delimiter=delimiter, encoding=encoding)

    requested_zone_workers = int(performance.get("zone_workers", 2))
    zone_workers = effective_worker_count(requested_zone_workers, upper_bound=2)
    progress_every_rows = int(performance.get("progress_every_rows", 250_000))
    validate_first_rows = int(performance.get("validate_first_rows", 32))
    validate_every_rows = int(performance.get("validate_every_rows", 100_000))
    io_buffer_bytes = int(performance.get("io_buffer_bytes", 16 * 1024 * 1024))
    batch_rows = int(performance.get("batch_rows", 16_384))
    started = perf_counter()
    metrics: dict[str, dict[str, Any]] = {}
    outputs: dict[str, str] = {}
    tasks: list[_ZoneTask] = []
    for zone in (ZoneId.Z2, ZoneId.Z3):
        zone_key = zone.value.lower()
        input_path = assigned_dir / str(
            transform_out.get(
                f"{zone_key}_contract_15min_filename_template",
                f"retiros_asignados_cne_15min__{zone_key}__{{yyyymm}}.csv",
            )
        ).format(yyyymm=yyyymm)
        detail_path = purchase_dir / str(
            out.get(
                f"{zone_key}_contract_15min_filename_template",
                f"energia_pto_compra_cne_15min__{zone_key}__{{yyyymm}}.csv",
            )
        ).format(yyyymm=yyyymm)
        aggregate_path = purchase_dir / str(
            out.get(
                f"{zone_key}_15min_filename_template",
                f"energia_pto_compra_15min__{zone_key}__{{yyyymm}}.csv",
            )
        ).format(yyyymm=yyyymm)
        tasks.append(
            _ZoneTask(
                zone=zone,
                input_path=input_path,
                detail_path=detail_path,
                aggregate_path=aggregate_path,
                barra_dict=barra_dict,
                fr_map=fr_map,
                valid_purchase_points=valid_points,
                cge_restrictions=restrictions,
                losses=losses,
                project=project,
                delimiter=delimiter,
                encoding=encoding,
                progress_every_rows=progress_every_rows,
                validate_first_rows=validate_first_rows,
                validate_every_rows=validate_every_rows,
                io_buffer_bytes=io_buffer_bytes,
                batch_rows=batch_rows,
            )
        )

    if zone_workers == 1:
        results = [_run_zone_task(task) for task in tasks]
    else:
        results = []
        spawn_context = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(
            max_workers=zone_workers,
            mp_context=spawn_context,
        ) as executor:
            futures = {executor.submit(_run_zone_task, task): task.zone for task in tasks}
            for future in as_completed(futures):
                zone = futures[future]
                print(f"{zone.value} · proceso finalizado", flush=True)
                results.append(future.result())

    for zone_name, zone_metrics, detail_output, aggregate_output in sorted(results):
        metrics[zone_name] = zone_metrics
        outputs[f"{zone_name}_contract"] = detail_output
        outputs[f"{zone_name}_v2"] = aggregate_output

    peak = max(
        peak_rss_bytes(),
        *(int(item.get("peak_rss_bytes", 0)) for item in metrics.values()),
    )
    total_worker_peak = sum(
        int(item.get("peak_rss_bytes", 0)) for item in metrics.values()
    )
    elapsed = max(perf_counter() - started, 1e-9)
    manifest_metrics: dict[str, Any] = {
        "filas_por_segundo_z2": metrics["Z2"]["filas_por_segundo"],
        "filas_por_segundo_z3": metrics["Z3"]["filas_por_segundo"],
        "segundos_procesamiento_z2": metrics["Z2"]["segundos_procesamiento"],
        "segundos_procesamiento_z3": metrics["Z3"]["segundos_procesamiento"],
        "modo_auditoria": "contractual_cne",
        "peak_memory_bytes_tracemalloc": peak,
        "peak_memory_bytes_rss_max_worker": peak,
        "peak_memory_bytes_rss_workers_sum": total_worker_peak,
        "zone_workers": zone_workers,
        "elapsed_seconds_total": elapsed,
        "detail_z2": metrics["Z2"],
        "detail_z3": metrics["Z3"],
    }
    payload = {
        "created_at_utc": utc_now_iso(),
        "yyyymm": yyyymm,
        "semester_id": semester_id,
        "contract_id": project.contract.contract_id,
        "methodology": {
            "status": "productive",
            "script_role": "energia_punto_compra_contractual_cne",
            "methodology_id": "ma_dvc_15min_contractual_cne_v1",
            "source_granularity": "15min_contractual_cne",
            "output_granularity": "15min",
            "routing_engine": "compiled_linear_routes_contractual_dense_exact_v5",
            "zone_workers": zone_workers,
            "contractual_identity_preserved": True,
            "aggregate_v2_derivation": "sum_from_contractual_detail",
            "audit_mode": "contractual_cne",
        },
        "inputs": {
            "config": str(config_path),
            "contract_config": str(project.contract_path),
            "barra_dict": str(barra_dict_path),
            "fr_normalized": str(fr_path),
            "puntos_compra_validos": str(purchase_points_path),
            "restricciones_cge": str(restrictions_path),
            "factor_perdidas": str(losses_path),
        },
        "outputs": outputs,
        "metrics": manifest_metrics,
    }
    summary_path = purchase_dir / str(
        out.get(
            "summary_15min_filename_template",
            "energia_pto_compra_15min__{yyyymm}__resumen.json",
        )
    ).format(yyyymm=yyyymm)
    manifest_path = purchase_dir / str(
        out.get(
            "manifest_15min_filename_template",
            "energia_pto_compra_15min__{yyyymm}__manifest.json",
        )
    ).format(yyyymm=yyyymm)
    cne_manifest_path = purchase_dir / str(
        out.get(
            "contract_energy_manifest_filename_template",
            "energia_pto_compra_cne_15min__{yyyymm}__manifest.json",
        )
    ).format(yyyymm=yyyymm)
    summary_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    manifest = {
        **payload,
        "hashes": {
            "barra_dict": sha256_file(barra_dict_path),
            "fr_normalized": sha256_file(fr_path),
            "puntos_compra_validos": sha256_file(purchase_points_path),
            "restricciones_cge": sha256_file(restrictions_path),
            "factor_perdidas": sha256_file(losses_path),
            **{key: sha256_file(Path(value)) for key, value in outputs.items()},
        },
    }
    serialized = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    manifest_path.write_text(serialized, encoding="utf-8")
    cne_manifest_path.write_text(serialized, encoding="utf-8")
    print(f"Energía punto compra CNE PASS · periodo={yyyymm}")
    print(f"Peak tracemalloc MiB: {peak / 1024 / 1024:.1f}")


if __name__ == "__main__":
    main()
