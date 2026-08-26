#!/usr/bin/env python3
"""Rutea energía CNE por FR/pérdidas y deriva el artefacto agregado v2."""

from __future__ import annotations

import argparse
import json
import tracemalloc
from collections import defaultdict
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
from licitacion_2025_02.domain.period import parse_period
from licitacion_2025_02.infrastructure.artifact_io import write_artifact_rows_atomic
from licitacion_2025_02.infrastructure.config import load_json
from licitacion_2025_02.infrastructure.contractual_artifact_io import (
    iter_contractual_csv,
    write_contractual_csv_atomic,
)
from licitacion_2025_02.infrastructure.contractual_sqlite_aggregate import (
    PurchaseContractAggregator,
)
from licitacion_2025_02.infrastructure.hashing import sha256_file
from licitacion_2025_02.infrastructure.logging import configure_logging
from licitacion_2025_02.infrastructure.paths import find_project_root, resolve_path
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


def _source_key(row: AssignedWithdrawalContractV1) -> tuple[str, ...]:
    """Identidad de la fila agregada v2 que fue subdividida en CNE."""

    return (
        row.intervalo_operacional,
        row.nombre_barra_retiro,
        str(row.tension_retiro_kv),
        row.clave,
        row.nombre_corto,
    )


def _route_for(
    row: AssignedWithdrawalContractV1,
    *,
    zone: ZoneId,
    barra_dict: dict[tuple[str, str], str],
    fr_map: dict[str, dict[str, Any]],
    valid_purchase_points: set[str],
    cge_restrictions: dict[str, set[str]],
    losses: dict[str, float],
    route_cache: dict[tuple[str, str, str], CompiledPurchaseRoute],
    project: ProjectConfiguration,
) -> CompiledPurchaseRoute:
    dict_key = (
        normalize_barra(row.nombre_barra_retiro),
        normalize_tension(row.tension_retiro_kv),
    )
    barra_fr = barra_dict.get(dict_key)
    if not barra_fr:
        raise ValueError(f"Sin diccionario barra→FR para {dict_key}.")
    fr_record = fr_map.get(barra_fr)
    if fr_record is None:
        raise ValueError(f"Sin factores FR para {barra_fr}.")
    sistema = str(fr_record["sistema"]).strip()
    if sistema not in losses:
        raise ValueError(f"Sin factor de pérdidas para sistema {sistema}.")

    method = row.metodo_asignacion.value
    route_key = (barra_fr, method, zone.value)
    cached = route_cache.get(route_key)
    if cached is not None:
        return cached

    entries = tuple(
        (str(point).strip(), str(factor))
        for point, factor in fr_record["entries"]
        if str(point).strip()
    )
    invalid_points = sorted(point for point, _factor in entries if point not in valid_purchase_points)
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
    route_cache[route_key] = route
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
) -> dict[str, Any]:
    route_cache: dict[tuple[str, str, str], CompiledPurchaseRoute] = {}
    source_count_acc: defaultdict[tuple[str, str], int] = defaultdict(int)
    interval_meta: dict[str, AssignedWithdrawalContractV1] = {}
    input_rows = 0
    input_energy = Decimal("0")
    routed_energy = Decimal("0")
    previous_source: tuple[str, ...] | None = None
    started = perf_counter()
    database_path = detail_path.with_suffix(detail_path.suffix + ".aggregate.sqlite")

    with PurchaseContractAggregator(database_path) as aggregator:
        for row in iter_contractual_csv(
            input_path,
            AssignedWithdrawalContractV1,
            delimiter=delimiter,
        ):
            if row.zona != zone:
                raise ValueError(
                    f"Fila {row.nombre_corto} en zona incorrecta: {row.zona.value}."
                )
            input_rows += 1
            input_energy += row.energia_asignada_contractual_kwh
            interval_meta.setdefault(row.intervalo_operacional, row)
            source_key = _source_key(row)
            first_contract_for_source = source_key != previous_source
            previous_source = source_key
            route = _route_for(
                row,
                zone=zone,
                barra_dict=barra_dict,
                fr_map=fr_map,
                valid_purchase_points=valid_purchase_points,
                cge_restrictions=cge_restrictions,
                losses=losses,
                route_cache=route_cache,
                project=project,
            )
            for point in route.points:
                energy = row.energia_asignada_contractual_kwh * point.total_multiplier
                routed_energy += energy
                if first_contract_for_source:
                    source_count_acc[(point.purchase_point, row.intervalo_operacional)] += 1
                aggregator.add(
                    PurchasePointContractEnergyV1(
                        periodo=row.periodo,
                        fecha_operacional=row.fecha_operacional,
                        hora_operacional=row.hora_operacional,
                        cuarto_hora=row.cuarto_hora,
                        hora_mes_operacional=row.hora_mes_operacional,
                        intervalo_operacional=row.intervalo_operacional,
                        timestamp_referencia=row.timestamp_referencia,
                        timestamp_referencia_ambigua=row.timestamp_referencia_ambigua,
                        zona=row.zona,
                        barra_punto_compra=point.purchase_point,
                        nombre_corto=row.nombre_corto,
                        concesionaria_id=row.concesionaria_id,
                        concesionaria_nombre=row.concesionaria_nombre,
                        distribuidora_id=row.distribuidora_id,
                        grupo_balance_id=row.grupo_balance_id,
                        grupo_balance_fuente=row.grupo_balance_fuente,
                        bloque_id=row.bloque_id,
                        metodo_asignacion=row.metodo_asignacion,
                        codigo_contrato_cne=row.codigo_contrato_cne,
                        suministrador_id=row.suministrador_id,
                        suministrador_nombre_fuente=row.suministrador_nombre_fuente,
                        participacion_contractual=row.participacion_contractual,
                        energia_punto_compra_kwh=energy,
                        source_rows_count=1,
                    )
                )

        aggregation_metrics = aggregator.finish()
        energy_acc: defaultdict[tuple[str, str], Decimal] = defaultdict(Decimal)
        detail_purchase_total = Decimal("0")

        def aggregated_detail_records():
            nonlocal detail_purchase_total
            for record in aggregator.rows():
                energy_acc[(record.barra_punto_compra, record.intervalo_operacional)] += (
                    record.energia_punto_compra_kwh
                )
                detail_purchase_total += record.energia_punto_compra_kwh
                yield record

        write_metrics = write_contractual_csv_atomic(
            detail_path,
            PurchasePointContractEnergyV1,
            aggregated_detail_records(),
            delimiter=delimiter,
        )

    purchase_points = sorted(
        {
            point
            for (point, _interval), energy in energy_acc.items()
            if abs(energy) > EPS
        }
    )
    intervals = sorted(
        interval_meta,
        key=lambda interval: (
            interval_meta[interval].fecha_operacional,
            interval_meta[interval].hora_operacional,
            interval_meta[interval].cuarto_hora,
        ),
    )
    aggregate_total = Decimal("0")

    def aggregate_records():
        nonlocal aggregate_total
        for purchase_point in purchase_points:
            for interval in intervals:
                source = interval_meta[interval]
                energy = energy_acc.get((purchase_point, interval), Decimal("0"))
                aggregate_total += energy
                yield (
                    "2.0.0",
                    "purchase_point_energy_interval",
                    source.periodo,
                    source.fecha_operacional.isoformat(),
                    source.hora_operacional,
                    source.cuarto_hora,
                    source.hora_mes_operacional,
                    source.intervalo_operacional,
                    source.timestamp_referencia or "",
                    "true" if source.timestamp_referencia_ambigua else "false",
                    zone.value,
                    purchase_point,
                    f"{energy:.12f}",
                    source_count_acc.get((purchase_point, interval), 0),
                )

    aggregate_write = write_artifact_rows_atomic(
        aggregate_path,
        EnergiaPuntoCompraIntervalV2,
        aggregate_records(),
        delimiter=delimiter,
        validate_first_rows=32,
        validate_every_rows=10_000,
    )
    delta = detail_purchase_total - aggregate_total
    if abs(delta) > PROJECTION_TOLERANCE_KWH:
        raise ValueError(
            f"Detalle CNE no concilia con proyección v2 {zone.value}: delta={delta} kWh."
        )
    elapsed = max(perf_counter() - started, 1e-9)
    return {
        "rows_input_contractual": input_rows,
        "raw_route_contributions": aggregation_metrics.raw_route_contributions,
        "rows_output_contractual": write_metrics.rows,
        "contractual_aggregation_ratio": (
            aggregation_metrics.raw_route_contributions / write_metrics.rows
            if write_metrics.rows
            else 0.0
        ),
        "rows_output_v2": aggregate_write.rows,
        "compiled_routes": len(route_cache),
        "purchase_points": len(purchase_points),
        "operational_intervals": len(intervals),
        "input_contract_energy_kwh": str(input_energy),
        "routed_contract_energy_before_aggregation_kwh": str(routed_energy),
        "purchase_contract_energy_kwh": str(detail_purchase_total),
        "purchase_v2_energy_kwh": str(aggregate_total),
        "projection_delta_kwh": str(delta),
        "segundos_procesamiento": elapsed,
        "filas_por_segundo": input_rows / elapsed if input_rows else 0.0,
        "detail_write_seconds": write_metrics.elapsed_seconds,
        "detail_size_bytes": write_metrics.size_bytes,
        "temporary_database_peak_bytes": aggregation_metrics.database_size_bytes,
        "aggregate_size_bytes": aggregate_path.stat().st_size,
    }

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

    tracemalloc.start()
    started = perf_counter()
    metrics: dict[str, dict[str, Any]] = {}
    outputs: dict[str, str] = {}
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
        metrics[zone.value] = _run_zone(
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
        )
        outputs[f"{zone.value}_contract"] = str(detail_path)
        outputs[f"{zone.value}_v2"] = str(aggregate_path)

    _current, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    elapsed = max(perf_counter() - started, 1e-9)
    manifest_metrics: dict[str, Any] = {
        "filas_por_segundo_z2": metrics["Z2"]["filas_por_segundo"],
        "filas_por_segundo_z3": metrics["Z3"]["filas_por_segundo"],
        "segundos_procesamiento_z2": metrics["Z2"]["segundos_procesamiento"],
        "segundos_procesamiento_z3": metrics["Z3"]["segundos_procesamiento"],
        "modo_auditoria": "contractual_cne",
        "peak_memory_bytes_tracemalloc": peak,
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
            "routing_engine": "compiled_linear_routes_contractual_v1",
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
