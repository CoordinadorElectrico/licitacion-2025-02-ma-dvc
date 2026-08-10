#!/usr/bin/env python3
"""Calcula MAi quinceminutal mediante el motor contractual Python."""

from __future__ import annotations

import argparse
import logging
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from licitacion_2025_02.application.artifact_adapters import ma_interval_from_mapping
from licitacion_2025_02.application.project_configuration import (
    ProjectConfiguration,
    load_project_configuration,
)
from licitacion_2025_02.application.run_context import utc_now_iso
from licitacion_2025_02.domain.artifacts import MAIntervalV2
from licitacion_2025_02.domain.calendar import (
    OperationalInterval,
    assign_hora_mes_operacional,
    calendar_metrics_from_rows,
    from_components,
    raise_if_critical,
)
from licitacion_2025_02.domain.contract import OfferPointConfig
from licitacion_2025_02.domain.errors import DataContractError
from licitacion_2025_02.domain.ma import calculate_ma
from licitacion_2025_02.domain.period import Period, parse_period
from licitacion_2025_02.domain.pricing import calculate_indexed_energy_price
from licitacion_2025_02.domain.units import as_decimal, decimal_to_text
from licitacion_2025_02.infrastructure.artifact_io import write_artifact_csv
from licitacion_2025_02.infrastructure.config import (
    load_json_object,
    write_json_atomic,
)
from licitacion_2025_02.infrastructure.csv_io import (
    get_first,
    parse_int_like,
    read_csv_dicts,
)
from licitacion_2025_02.infrastructure.hashing import fingerprint_file
from licitacion_2025_02.infrastructure.logging import configure_logging
from licitacion_2025_02.infrastructure.paths import (
    execution_reference_root,
    find_project_root,
    relative_to_root,
    resolve_path,
)

LOGGER = logging.getLogger("mai_15min")

CALCULATION_ENGINE = "python_decimal"
METHODOLOGY_ID = "ma_dvc_15min_valoriza_luego_agrega"

OUTPUT_FIELDS = list(MAIntervalV2.csv_fields())


@dataclass(frozen=True, slots=True)
class TargetPaths:
    """Rutas de entrada y salida asociadas a un punto de oferta."""

    offer_point: OfferPointConfig
    input_path: Path
    output_path: Path


def safe_filename(value: object) -> str:
    """Normaliza un valor para utilizarlo en un nombre de archivo."""

    return re.sub(r"[^A-Za-z0-9._-]+", "_", str(value).strip())


def source_date(row: Mapping[str, Any]) -> Any:
    """Obtiene la fecha operacional desde las columnas históricas de CMg."""

    value = get_first(
        row,
        (
            "fecha_operacional",
            "FECHA",
            "fecha",
            "Fecha_Medicion",
        ),
    )
    if str(value).strip() == "":
        raise DataContractError("Fila CMg sin fecha.")
    return value


def source_hour(row: Mapping[str, Any]) -> int:
    """Obtiene la hora operacional desde una fila CMg."""

    value = get_first(
        row,
        (
            "hora_operacional",
            "HORA",
            "hora",
        ),
    )
    return parse_int_like(value, field_name="hora_operacional")


def source_quarter(row: Mapping[str, Any]) -> int:
    """Deriva el cuarto dentro de la hora sin confundirlo con el correlativo mensual."""

    minute_value = get_first(row, ("MINUTO", "minuto"), default="")

    if str(minute_value).strip() != "":
        minute = parse_int_like(minute_value, field_name="minuto")
        if minute not in {0, 15, 30, 45}:
            raise DataContractError(
                f"Minuto CMg fuera de la grilla 15min: {minute}."
            )
        return minute // 15 + 1

    quarter_value = get_first(
        row,
        ("cuarto_hora", "Cuarto de Hora", "cuarto_de_hora"),
        default="",
    )

    if str(quarter_value).strip() == "":
        raise DataContractError(
            "La fila CMg no contiene MINUTO ni Cuarto de Hora."
        )

    observed = parse_int_like(
        quarter_value,
        field_name="Cuarto de Hora",
    )

    if 1 <= observed <= 4:
        return observed

    return (observed - 1) % 4 + 1


def source_global_quarter(row: Mapping[str, Any]) -> int | None:
    """Obtiene el correlativo quinceminutal mensual cuando está disponible."""

    value = get_first(
        row,
        ("Cuarto de Hora", "cuarto_hora_mes", "qh_mes"),
        default="",
    )

    if str(value).strip() == "":
        return None

    return parse_int_like(value, field_name="Cuarto de Hora mensual")


def build_operational_intervals(
    rows: list[dict[str, str]],
) -> list[OperationalInterval]:
    """Construye y numera las identidades operacionales de un dataset CMg."""

    intervals = [
        from_components(
            source_date(row),
            source_hour(row),
            source_quarter(row),
            source="cmg_15min",
        )
        for row in rows
    ]

    assigned = assign_hora_mes_operacional(intervals)
    observed_keys = [interval.intervalo_operacional for interval in assigned]

    if len(observed_keys) != len(set(observed_keys)):
        counter = Counter(observed_keys)
        duplicates = sorted(
            key for key, count in counter.items() if count > 1
        )
        raise DataContractError(
            "Existen intervalos operacionales duplicados en el CMg: "
            f"{duplicates[:10]}."
        )

    return assigned


def input_path_for_offer_point(
    *,
    processed_dir: Path,
    period: Period,
    offer_point: OfferPointConfig,
    config: Mapping[str, Any],
) -> Path:
    """Resuelve el CMg 15min de un punto de oferta."""

    output = config.get("output")
    output_cfg = output if isinstance(output, Mapping) else {}

    domain_subdir = str(output_cfg.get("domain_subdir", "ma")).strip()
    stage_subdir = str(
        output_cfg.get("stage_subdir_15min", "15min")
    ).strip()
    template = str(
        output_cfg.get(
            "template_15min",
            "{base}__{barra}__{tension}.csv",
        )
    )

    filename = template.format(
        base=f"cmg{period.yymm}_15min",
        barra=safe_filename(offer_point.source_bar_name),
        tension=offer_point.tension_kv,
        yyyymm=period.yyyymm,
        yymm=period.yymm,
    )

    return (
        processed_dir
        / period.yyyymm
        / domain_subdir
        / stage_subdir
        / filename
    ).resolve()


def output_path_for_offer_point(
    *,
    processed_dir: Path,
    period: Period,
    offer_point: OfferPointConfig,
    config: Mapping[str, Any],
    output_dir_override: Path | None,
) -> Path:
    """Resuelve el CSV MAi de una zona."""

    output = config.get("output")
    output_cfg = output if isinstance(output, Mapping) else {}

    zone = offer_point.zone.value.lower()

    if output_dir_override is not None:
        return (
            output_dir_override.resolve()
            / f"mai_15min__{zone}__{period.yyyymm}.csv"
        )

    domain_subdir = str(output_cfg.get("domain_subdir", "ma")).strip()
    stage_subdir = str(
        output_cfg.get("stage_subdir_mai_15min", "mai_15min")
    ).strip()
    template = str(
        output_cfg.get(
            f"template_mai_15min_{zone}",
            f"mai_15min__{zone}__{{yyyymm}}.csv",
        )
    )

    return (
        processed_dir
        / period.yyyymm
        / domain_subdir
        / stage_subdir
        / template.format(yyyymm=period.yyyymm)
    ).resolve()


def target_paths(
    *,
    project: ProjectConfiguration,
    processed_dir: Path,
    period: Period,
    config: Mapping[str, Any],
    output_dir_override: Path | None,
) -> tuple[TargetPaths, ...]:
    """Construye las rutas de ambos puntos de oferta desde el contrato."""

    return tuple(
        TargetPaths(
            offer_point=offer_point,
            input_path=input_path_for_offer_point(
                processed_dir=processed_dir,
                period=period,
                offer_point=offer_point,
                config=config,
            ),
            output_path=output_path_for_offer_point(
                processed_dir=processed_dir,
                period=period,
                offer_point=offer_point,
                config=config,
                output_dir_override=output_dir_override,
            ),
        )
        for offer_point in project.contract.offer_points
    )


def calculate_target_rows(
    *,
    rows: list[dict[str, str]],
    intervals: list[OperationalInterval],
    target: TargetPaths,
    period: Period,
    price_energy_usd_mwh: Decimal,
    project: ProjectConfiguration,
    reference_root: Path,
) -> list[MAIntervalV2]:
    """Aplica el motor MA y valida el contrato canónico de cada fila."""

    if len(rows) != len(intervals):
        raise DataContractError(
            "La cantidad de filas CMg no coincide con los intervalos "
            "operacionales construidos."
        )

    thresholds = project.contract.thresholds
    zone = target.offer_point.zone.value.lower()
    output_rows: list[MAIntervalV2] = []

    for row, interval in zip(rows, intervals, strict=True):
        cmg = as_decimal(
            get_first(
                row,
                ("CMg[USD/MWh]", "cmg_usd_mwh", "CMg", "cmg"),
            ),
            field_name="cmg_usd_mwh",
        )
        result = calculate_ma(
            cmg,
            price_energy_usd_mwh,
            thresholds,
        )
        output_rows.append(
            ma_interval_from_mapping(
                {
                    "periodo": period.yyyymm,
                    "fecha_operacional": interval.fecha_operacional,
                    "hora_operacional": interval.hora_operacional,
                    "cuarto_hora": interval.cuarto_hora,
                    "hora_mes_operacional": interval.hora_mes_operacional,
                    "intervalo_operacional": interval.intervalo_operacional,
                    "timestamp_referencia": interval.timestamp_referencia,
                    "timestamp_referencia_ambigua": (
                        interval.timestamp_referencia_ambigua
                    ),
                    "zona": target.offer_point.zone.value,
                    "barra_oferta": target.offer_point.source_bar_name,
                    "tension_oferta_kv": target.offer_point.tension_kv,
                    "cmg_usd_mwh": decimal_to_text(result.cmg_usd_mwh),
                    "precio_energia_indexado_usd_mwh": decimal_to_text(
                        result.price_energy_usd_mwh
                    ),
                    "pci_usd_mwh": decimal_to_text(result.pci_usd_mwh),
                    "pmme_usd_mwh": decimal_to_text(
                        project.contract.ma.pmme_usd_mwh
                    ),
                    "limite_inferior_usd_mwh": decimal_to_text(
                        thresholds.lower_cap_usd_mwh
                    ),
                    "limite_activacion_inferior_usd_mwh": decimal_to_text(
                        thresholds.lower_trigger_usd_mwh
                    ),
                    "limite_activacion_superior_usd_mwh": decimal_to_text(
                        thresholds.upper_trigger_usd_mwh
                    ),
                    "limite_superior_usd_mwh": decimal_to_text(
                        thresholds.upper_cap_usd_mwh
                    ),
                    "banda_ma": result.band.value,
                    "mai_usd_mwh": decimal_to_text(result.mai_usd_mwh),
                    "fuente_cmg": relative_to_root(
                        target.input_path,
                        reference_root,
                    ),
                    "metodologia_calculo": METHODOLOGY_ID,
                    "motor_calculo": CALCULATION_ENGINE,
                }
            )
        )

    return output_rows


def summarize_rows(rows: list[MAIntervalV2]) -> dict[str, object]:
    """Construye estadísticas determinísticas de una salida MAi."""

    cmg_values = [row.cmg_usd_mwh for row in rows]
    mai_values = [row.mai_usd_mwh for row in rows]
    bands = Counter(row.banda_ma.value for row in rows)

    return {
        "rows": len(rows),
        "cmg_min_usd_mwh": str(min(cmg_values)),
        "cmg_max_usd_mwh": str(max(cmg_values)),
        "cmg_average_usd_mwh": str(
            sum(cmg_values, start=Decimal("0")) / Decimal(len(cmg_values))
        ),
        "mai_min_usd_mwh": str(min(mai_values)),
        "mai_max_usd_mwh": str(max(mai_values)),
        "mai_average_usd_mwh": str(
            sum(mai_values, start=Decimal("0")) / Decimal(len(mai_values))
        ),
        "non_zero_mai_intervals": sum(value != 0 for value in mai_values),
        "band_counts": dict(sorted(bands.items())),
    }


def output_control_paths(
    *,
    targets: tuple[TargetPaths, ...],
    period: Period,
    config: Mapping[str, Any],
    output_dir_override: Path | None,
) -> tuple[Path, Path]:
    """Resuelve resumen y manifest junto a las salidas MAi."""

    if not targets:
        raise DataContractError("No existen puntos de oferta configurados.")

    output = config.get("output")
    output_cfg = output if isinstance(output, Mapping) else {}
    output_dir = (
        output_dir_override.resolve()
        if output_dir_override is not None
        else targets[0].output_path.parent
    )
    summary_template = str(
        output_cfg.get(
            "template_mai_15min_summary",
            "mai_15min__{yyyymm}__resumen.json",
        )
    )
    manifest_template = str(
        output_cfg.get(
            "template_mai_15min_manifest",
            "mai_15min__{yyyymm}__manifest.json",
        )
    )

    return (
        output_dir
        / summary_template.format(yyyymm=period.yyyymm),
        output_dir
        / manifest_template.format(yyyymm=period.yyyymm),
    )


def build_arg_parser() -> argparse.ArgumentParser:
    """Construye la interfaz histórica del step productivo."""

    parser = argparse.ArgumentParser(
        description=(
            "Calcula PrecioEnergía, PCi y MAi a 15 minutos mediante "
            "el motor contractual Python; Microsoft Excel no es requerido."
        )
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--periodo",
        help="Período YYYY-MM o YYYYMM.",
    )
    group.add_argument(
        "--yymm",
        help="Período histórico YYMM.",
    )
    parser.add_argument(
        "--config",
        default=None,
        help=(
            "Ruta de config/cmg_extract.json. "
            "Por defecto se utiliza la configuración del repositorio."
        ),
    )
    parser.add_argument(
        "--methodology-config",
        default=None,
        help=(
            "Ruta de config/calculation_methodology.json. "
            "Se conserva por compatibilidad y trazabilidad."
        ),
    )
    parser.add_argument(
        "--contract-config",
        default=None,
        help=(
            "Perfil contractual TOML. Por defecto utiliza el contrato "
            "productivo configurado en el repositorio."
        ),
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help=(
            "Directorio alternativo de salida, útil para validaciones "
            "sin sobrescribir resultados productivos."
        ),
    )
    parser.add_argument(
        "--delimiter",
        default=None,
        help="Override del delimitador CSV.",
    )
    parser.add_argument(
        "--encoding",
        default=None,
        help="Override del encoding CSV.",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        help="DEBUG, INFO, WARNING o ERROR.",
    )
    return parser


def main() -> None:
    """Ejecuta el cálculo MAi para ambos puntos de oferta."""

    args = build_arg_parser().parse_args()
    configure_logging(args.log_level)

    period = parse_period(args.yymm or args.periodo)
    repo_root = find_project_root(Path(__file__).resolve().parent)
    config_path = (
        Path(args.config).resolve()
        if args.config
        else (repo_root / "config" / "cmg_extract.json").resolve()
    )
    methodology_path = (
        Path(args.methodology_config).resolve()
        if args.methodology_config
        else (
            repo_root
            / "config"
            / "calculation_methodology.json"
        ).resolve()
    )
    output_dir_override = (
        None
        if args.output_dir is None
        else Path(args.output_dir).resolve()
    )

    contract_path = (
        resolve_path(repo_root, args.contract_config)
        if args.contract_config
        else None
    )
    project = load_project_configuration(
        repo_root,
        contract_path=contract_path,
    )
    cmg_config = load_json_object(config_path)
    methodology = load_json_object(methodology_path)
    methodology_id = str(
        (
            methodology.get("methodology")
            if isinstance(methodology.get("methodology"), Mapping)
            else {}
        ).get("methodology_id", METHODOLOGY_ID)
    )

    paths = cmg_config.get("paths")
    paths_cfg = paths if isinstance(paths, Mapping) else {}
    processed_dir = resolve_path(
        repo_root,
        str(paths_cfg.get("processed_dir", "data/processed")),
    )
    reference_root = execution_reference_root(
        repo_root,
        config_path.parent,
        processed_dir,
    )

    input_config = cmg_config.get("input")
    input_cfg = (
        input_config if isinstance(input_config, Mapping) else {}
    )
    delimiter = (
        args.delimiter
        if args.delimiter is not None
        else str(input_cfg.get("delimiter", ";"))
    )
    encoding = (
        args.encoding
        if args.encoding is not None
        else str(input_cfg.get("encoding", "utf-8"))
    )

    price_result = calculate_indexed_energy_price(
        project.contract,
        project.cpi_observations(),
        period,
    )
    expected_profile = project.expected_calendar_profile(period)
    targets = target_paths(
        project=project,
        processed_dir=processed_dir,
        period=period,
        config=cmg_config,
        output_dir_override=output_dir_override,
    )
    summary_path, manifest_path = output_control_paths(
        targets=targets,
        period=period,
        config=cmg_config,
        output_dir_override=output_dir_override,
    )

    LOGGER.info("Período: %s", period.iso)
    LOGGER.info("Motor: %s", CALCULATION_ENGINE)
    LOGGER.info(
        "PrecioEnergía: %s US$/MWh",
        price_result.price_energy_usd_mwh,
    )

    zones: dict[str, object] = {}
    inputs: dict[str, object] = {}
    outputs: dict[str, object] = {}
    calendar_by_zone: dict[str, object] = {}

    for target in targets:
        rows = read_csv_dicts(
            target.input_path,
            delimiter=delimiter,
            encoding=encoding,
        )

        if not rows:
            raise DataContractError(
                f"CSV CMg sin filas: {target.input_path}."
            )

        intervals = build_operational_intervals(rows)
        output_rows = calculate_target_rows(
            rows=rows,
            intervals=intervals,
            target=target,
            period=period,
            price_energy_usd_mwh=(
                price_result.price_energy_usd_mwh
            ),
            project=project,
            reference_root=reference_root,
        )
        calendar_metrics = calendar_metrics_from_rows(
            (row.to_csv_row() for row in output_rows),
            scope_name=(
                "mai_15min_"
                f"{target.offer_point.zone.value.lower()}"
            ),
            expected_profile=expected_profile,
        )
        raise_if_critical(calendar_metrics["validation_issues"])

        write_artifact_csv(
            target.output_path,
            MAIntervalV2,
            output_rows,
            delimiter=delimiter,
            encoding="utf-8",
            atomic=True,
        )

        zone = target.offer_point.zone.value.lower()
        input_fingerprint = fingerprint_file(
            target.input_path,
            relative_to=reference_root,
        )
        output_fingerprint = fingerprint_file(
            target.output_path,
            relative_to=reference_root,
        )

        inputs[zone] = input_fingerprint.to_dict()
        outputs[zone] = output_fingerprint.to_dict()
        calendar_by_zone[zone] = calendar_metrics
        zones[zone] = {
            "zone": zone,
            "offer_point": target.offer_point.source_bar_name,
            "tension_kv": target.offer_point.tension_kv,
            "input": input_fingerprint.to_dict(),
            "output": output_fingerprint.to_dict(),
            "statistics": summarize_rows(output_rows),
            "operational_calendar": calendar_metrics,
        }

        LOGGER.info(
            "Zona %s OK · %s filas · %s",
            zone.upper(),
            f"{len(output_rows):,}",
            target.output_path,
        )

    summary = {
        "created_at_utc": utc_now_iso(),
        "period": period.iso,
        "yyyymm": period.yyyymm,
        "yymm": period.yymm,
        "methodology_id": methodology_id,
        "calculation_engine": CALCULATION_ENGINE,
        "source_granularity": "15min",
        "output_granularity": "15min",
        "price_calculation": price_result.as_dict(),
        "contract_parameters": {
            "pmme_usd_mwh": str(
                project.contract.ma.pmme_usd_mwh
            ),
            "thresholds_usd_mwh": {
                key: str(value)
                for key, value in (
                    project.contract.thresholds
                    .as_labelled_mapping()
                    .items()
                )
            },
        },
        "operational_calendar": {
            "expected_month_profile": expected_profile,
            "zones": calendar_by_zone,
        },
        "zones": zones,
    }

    manifest = {
        "created_at_utc": utc_now_iso(),
        "script": Path(__file__).resolve().as_posix(),
        "period": period.iso,
        "yyyymm": period.yyyymm,
        "methodology": {
            "methodology_id": methodology_id,
            "calculation_engine": CALCULATION_ENGINE,
            "excel_required_for_calculation": False,
            "source_granularity": "15min",
            "output_granularity": "15min",
            "primary_interval_key": "intervalo_operacional",
        },
        "configuration": {
            "contract": project.contract_path.as_posix(),
            "calendar": project.calendar_path.as_posix(),
            "cpi_registry": project.cpi_registry_path.as_posix(),
            "cmg_extract": config_path.as_posix(),
            "calculation_methodology": methodology_path.as_posix(),
        },
        "price_calculation": price_result.as_dict(),
        "inputs": inputs,
        "outputs": {
            **outputs,
            "summary": summary_path.as_posix(),
            "manifest": manifest_path.as_posix(),
        },
        "schema": {
            "schema_id": MAIntervalV2.schema_id,
            "schema_version": "2.0.0",
            "artifact_type": MAIntervalV2.artifact_type_value.value,
            "fields": OUTPUT_FIELDS,
            "semantic_changes": {
                "pci_field_is_explicit": True,
                "indexed_energy_price_field_is_explicit": True,
            },
        },
        "operational_calendar": {
            "expected_month_profile": expected_profile,
            "zones": calendar_by_zone,
        },
    }

    write_json_atomic(summary_path, summary)
    write_json_atomic(manifest_path, manifest)

    LOGGER.info("Resumen: %s", summary_path)
    LOGGER.info("Manifest: %s", manifest_path)


if __name__ == "__main__":
    main()
