#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.application.run_context import utc_now_iso
from licitacion_2025_02.domain.period import period_ids
from licitacion_2025_02.infrastructure.config import load_json_object as load_config_json
from licitacion_2025_02.infrastructure.logging import configure_logging
from licitacion_2025_02.infrastructure.paths import find_project_root, resolve_path


LOGGER = logging.getLogger("cmg_extract")



@dataclass(frozen=True)
class Target:
    barra: str
    tension: int
    zona: Optional[str] = None
    role: Optional[str] = None


@dataclass
class WriterState:
    target: Target
    path: Path
    fh: Any
    writer: csv.DictWriter
    rows: int = 0


def normalize_barra(value: Any) -> str:
    return str(value).strip().upper()


def normalize_tension(value: Any) -> str:
    """
    Normaliza tensión a string de entero.

    Ejemplos:
      - '220'   -> '220'
      - '220.0' -> '220'
      - '220,0' -> '220'
    """
    v = str(value).strip().replace(",", ".")
    if not v:
        return ""

    try:
        return str(int(float(v)))
    except ValueError:
        return str(value).strip()


def safe_filename(value: Any) -> str:
    """
    Sanitiza texto para nombre de archivo cross-platform.

    Mantiene letras, números, '.', '-', '_' y reemplaza lo demás por '_'.
    """
    s = str(value).strip()
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s)


def base_from_input_filename(input_path: Path) -> str:
    """
    Ejemplo:
      'cmg2601_15min_formateado.csv' -> 'cmg2601_15min'
    """
    stem = input_path.stem
    return re.sub(r"_formateado$", "", stem, flags=re.IGNORECASE)


def field_lookup(fieldnames: List[str]) -> Dict[str, str]:
    """
    Crea un diccionario tolerante a espacios y mayúsculas/minúsculas.

    Retorna:
      nombre_normalizado -> nombre_real_en_csv
    """
    return {str(name).strip().lower(): name for name in fieldnames}


def require_columns(fieldnames: List[str], required: List[str], *, source_name: str) -> Dict[str, str]:
    lookup = field_lookup(fieldnames)
    missing = [col for col in required if col.lower() not in lookup]

    if missing:
        raise ValueError(
            f"Faltan columnas requeridas en {source_name}: {missing} | "
            f"Columnas detectadas: {fieldnames}"
        )

    return lookup


def target_key(target: Target) -> Tuple[str, str]:
    return normalize_barra(target.barra), str(int(target.tension))


def parse_targets_from_cli(items: Optional[List[str]]) -> List[Target]:
    """
    Permite override por CLI.

    Formatos admitidos:
      --target "A.JAHUEL:220"
      --target "A.JAHUEL:220:z2"
    """
    if not items:
        return []

    out: List[Target] = []

    for raw in items:
        parts = [p.strip() for p in raw.split(":")]
        if len(parts) not in (2, 3):
            raise ValueError(
                f"Target inválido '{raw}'. Usa 'BARRA:TENSION' o 'BARRA:TENSION:ZONA'."
            )

        barra = parts[0]
        tension = parts[1]
        zona = parts[2] if len(parts) == 3 else None

        if not barra:
            raise ValueError(f"Target inválido '{raw}': barra vacía.")

        try:
            tension_int = int(float(tension.replace(",", ".")))
        except ValueError as exc:
            raise ValueError(f"Target inválido '{raw}': tensión no numérica.") from exc

        out.append(Target(barra=barra, tension=tension_int, zona=zona, role="cli_override"))

    return out


def load_targets_from_config(targets_cfg: Any) -> List[Target]:
    if not isinstance(targets_cfg, list):
        raise ValueError("La clave 'targets' del config debe ser una lista.")

    targets: List[Target] = []

    for item in targets_cfg:
        if not isinstance(item, dict):
            raise ValueError(f"Target inválido en config: {item}")

        if "barra" not in item or "tension" not in item:
            raise ValueError(f"Target incompleto en config: {item}")

        barra = str(item["barra"]).strip()
        if not barra:
            raise ValueError(f"Target con barra vacía en config: {item}")

        try:
            tension = int(float(str(item["tension"]).replace(",", ".")))
        except ValueError as exc:
            raise ValueError(f"Target con tensión inválida en config: {item}") from exc

        zona = str(item.get("zona")).strip() if item.get("zona") is not None else None
        role = str(item.get("role")).strip() if item.get("role") is not None else None

        targets.append(Target(barra=barra, tension=tension, zona=zona, role=role))

    if not targets:
        raise ValueError("No se encontraron targets en el config.")

    return targets


def validate_unique_targets(targets: List[Target]) -> None:
    seen: Dict[Tuple[str, str], Target] = {}

    for target in targets:
        key = target_key(target)

        if key in seen:
            raise ValueError(
                "Targets duplicados luego de normalizar barra+tensión: "
                f"{seen[key]} y {target}"
            )

        seen[key] = target


def extract_cmg_targets(
    input_path: Path,
    output_dir: Path,
    targets: List[Target],
    *,
    yyyymm: str,
    yymm: str,
    delimiter: str = ";",
    encoding: str = "utf-8",
    output_template: str = "{base}__{barra}__{tension}.csv",
    drop_empty: bool = False,
    write_manifest: bool = True,
    methodology: Optional[Dict[str, Any]] = None,
    log_every: int = 2_000_000,
) -> Dict[str, Any]:
    """
    Extrae CMg por barra+tensión desde un archivo mensual 15min.

    Lee el CSV fuente una sola vez y genera un CSV por target.
    La granularidad de salida se conserva igual a la fuente: 15 minutos.
    """
    if not input_path.exists():
        raise FileNotFoundError(f"No existe el archivo de entrada: {input_path}")

    if not targets:
        raise ValueError("No se especificaron targets. Define 'targets' en el config o usa --target.")

    validate_unique_targets(targets)
    output_dir.mkdir(parents=True, exist_ok=True)

    key_to_target: Dict[Tuple[str, str], Target] = {target_key(t): t for t in targets}
    writers: Dict[Tuple[str, str], WriterState] = {}

    total_rows = 0
    matched_rows = 0
    input_fieldnames: List[str] = []
    output_paths_seen: set[Path] = set()

    base_name = base_from_input_filename(input_path)

    with ExitStack() as stack:
        f_in = stack.enter_context(input_path.open("r", encoding=encoding, errors="replace", newline=""))
        reader = csv.DictReader(f_in, delimiter=delimiter)

        if reader.fieldnames is None:
            raise ValueError(f"El CSV no tiene encabezado o no se pudo leer correctamente: {input_path}")

        input_fieldnames = list(reader.fieldnames)
        lookup = require_columns(
            input_fieldnames,
            ["nombre_barra", "tension"],
            source_name=input_path.name,
        )

        barra_col = lookup["nombre_barra"]
        tension_col = lookup["tension"]

        for target in targets:
            barra_safe = safe_filename(target.barra)
            tension_safe = safe_filename(str(int(target.tension)))

            out_name = output_template.format(
                base=base_name,
                barra=barra_safe,
                tension=tension_safe,
                yyyymm=yyyymm,
                yymm=yymm,
            )
            out_path = (output_dir / out_name).resolve()

            if out_path in output_paths_seen:
                raise ValueError(f"Dos targets generan el mismo archivo de salida: {out_path}")

            output_paths_seen.add(out_path)

            fh = stack.enter_context(out_path.open("w", encoding=encoding, errors="replace", newline=""))
            writer = csv.DictWriter(fh, fieldnames=input_fieldnames, delimiter=delimiter)
            writer.writeheader()

            writers[target_key(target)] = WriterState(
                target=target,
                path=out_path,
                fh=fh,
                writer=writer,
                rows=0,
            )

        for row in reader:
            total_rows += 1

            if log_every > 0 and total_rows % log_every == 0:
                LOGGER.info("Filas leídas acumuladas: %s", f"{total_rows:,}")

            key = (
                normalize_barra(row.get(barra_col, "")),
                normalize_tension(row.get(tension_col, "")),
            )

            state = writers.get(key)
            if state is None:
                continue

            # Evita problemas si DictReader crea claves extra por filas con más campos que encabezados.
            out_row = {field: row.get(field, "") for field in input_fieldnames}
            state.writer.writerow(out_row)
            state.rows += 1
            matched_rows += 1

    if drop_empty:
        for state in writers.values():
            if state.rows == 0 and state.path.exists():
                state.path.unlink(missing_ok=True)

    empty_targets = [
        {
            "barra": state.target.barra,
            "tension": int(state.target.tension),
            "zona": state.target.zona,
            "output_path": str(state.path),
        }
        for state in writers.values()
        if state.rows == 0
    ]

    manifest: Dict[str, Any] = {
        "created_at_utc": utc_now_iso(),
        "period": {
            "yyyymm": yyyymm,
            "yymm": yymm,
        },
        "methodology": methodology or {},
        "granularity": {
            "source": (methodology or {}).get("source_granularity", "15min"),
            "output": "15min",
            "role": "fuente_primaria_ma",
        },
        "input": {
            "path": str(input_path),
            "delimiter": delimiter,
            "encoding": encoding,
            "fieldnames": input_fieldnames,
        },
        "output": {
            "dir": str(output_dir),
            "template": output_template,
            "drop_empty": drop_empty,
        },
        "metrics": {
            "total_rows_read": total_rows,
            "total_rows_matched": matched_rows,
            "targets_count": len(targets),
            "empty_targets_count": len(empty_targets),
        },
        "targets": [
            {
                "barra": state.target.barra,
                "tension": int(state.target.tension),
                "zona": state.target.zona,
                "role": state.target.role,
                "rows_written": state.rows,
                "output_path": str(state.path),
                "status": "OK" if state.rows > 0 else "EMPTY",
            }
            for state in writers.values()
        ],
        "empty_targets": empty_targets,
    }

    if write_manifest:
        manifest_path = (output_dir / f"{base_name}__manifest.json").resolve()
        manifest["manifest_path"] = str(manifest_path)
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    return manifest


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extrae CMg quinceminutal por barra+tensión desde un CSV mensual."
    )

    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Ruta al config JSON. Default: <repo>/config/cmg_extract.json",
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--periodo", type=str, help="Periodo 'YYYY-MM' o 'YYYYMM' (ej: 2026-01).")
    group.add_argument("--yymm", type=str, help="YYMM directo (ej: 2601).")

    parser.add_argument(
        "--target",
        action="append",
        default=None,
        help="Target 'BARRA:TENSION' o 'BARRA:TENSION:ZONA'. Repetible. Si se usa, sobreescribe targets del config.",
    )

    parser.add_argument(
        "--contract-config",
        type=str,
        default=None,
        help=(
            "Perfil contractual TOML. Por defecto utiliza el contrato "
            "productivo configurado en el repositorio."
        ),
    )
    parser.add_argument("--raw-dir", type=str, default=None, help="Override del directorio raw.")
    parser.add_argument("--processed-dir", type=str, default=None, help="Override del directorio processed.")
    parser.add_argument("--log-level", type=str, default="INFO", help="DEBUG, INFO, WARNING, ERROR")

    return parser


def main() -> None:
    args = build_arg_parser().parse_args()

    configure_logging(args.log_level)

    script_path = Path(__file__).resolve()
    repo_root = find_project_root(script_path.parent)

    default_config = repo_root / "config" / "cmg_extract.json"
    config_path = Path(args.config).resolve() if args.config else default_config

    config = load_config_json(config_path)
    LOGGER.info("Config cargado: %s", config_path)

    periodo_input = args.yymm.strip() if args.yymm else args.periodo.strip()
    yyyymm, yymm = period_ids(periodo_input)

    paths_cfg = config.get("paths") or {}
    raw_dir_cfg = str(paths_cfg.get("raw_dir", "data/raw"))
    processed_dir_cfg = str(paths_cfg.get("processed_dir", "data/processed"))

    raw_dir = resolve_path(repo_root, args.raw_dir) if args.raw_dir else resolve_path(repo_root, raw_dir_cfg)
    processed_dir = (
        resolve_path(repo_root, args.processed_dir)
        if args.processed_dir
        else resolve_path(repo_root, processed_dir_cfg)
    )

    input_cfg = config.get("input") or {}
    raw_subdir_cmg = str(input_cfg.get("raw_subdir_cmg", "cmg")).strip()
    pattern = str(input_cfg.get("pattern", "cmg{yymm}_15min_formateado.csv"))
    delimiter = str(input_cfg.get("delimiter", ";"))
    encoding = str(input_cfg.get("encoding", "utf-8"))

    input_name = pattern.format(yyyymm=yyyymm, yymm=yymm)
    input_path = (raw_dir / yyyymm / raw_subdir_cmg / input_name).resolve()

    output_cfg = config.get("output") or {}
    domain_subdir = str(output_cfg.get("domain_subdir", "ma")).strip()
    stage_15min = str(output_cfg.get("stage_subdir_15min", "15min")).strip()
    output_template = str(output_cfg.get("template_15min", "{base}__{barra}__{tension}.csv"))
    drop_empty = bool(output_cfg.get("drop_empty", False))
    write_manifest = bool(output_cfg.get("write_manifest", True))

    output_dir = (processed_dir / yyyymm / domain_subdir / stage_15min).resolve()

    contract_path = (
        resolve_path(repo_root, args.contract_config)
        if args.contract_config
        else None
    )
    project_config = load_project_configuration(
        repo_root,
        contract_path=contract_path,
    )
    targets_cli = parse_targets_from_cli(args.target)
    if targets_cli:
        targets = targets_cli
        LOGGER.warning(
            "Se utilizará override CLI de puntos de oferta: %s",
            [(t.barra, t.tension, t.zona) for t in targets],
        )
    else:
        targets = [
            Target(
                barra=point.source_bar_name,
                tension=point.tension_kv,
                zona=point.zone.value.lower(),
                role="barra_oferta_contractual",
            )
            for point in project_config.contract.offer_points
        ]
        LOGGER.info(
            "Puntos de oferta desde contrato %s: %s",
            project_config.contract.contract_id,
            [(t.barra, t.tension, t.zona) for t in targets],
        )

    methodology_cfg = {
        **(config.get("methodology") or {}),
        "contract_id": project_config.contract.contract_id,
        "contract_config": str(project_config.contract_path),
    }

    manifest = extract_cmg_targets(
        input_path=input_path,
        output_dir=output_dir,
        targets=targets,
        yyyymm=yyyymm,
        yymm=yymm,
        delimiter=delimiter,
        encoding=encoding,
        output_template=output_template,
        drop_empty=drop_empty,
        write_manifest=write_manifest,
        methodology=methodology_cfg,
    )

    LOGGER.info(
        "Extracción terminada | periodo=%s | leídas=%s | matcheadas=%s",
        yyyymm,
        f"{manifest['metrics']['total_rows_read']:,}",
        f"{manifest['metrics']['total_rows_matched']:,}",
    )

    for target in manifest["targets"]:
        log_msg = (
            f"{target['barra']} {target['tension']} | "
            f"zona={target.get('zona')} | "
            f"filas={target['rows_written']} | "
            f"{target['status']}"
        )

        if target["status"] == "OK":
            LOGGER.info("-> %s", log_msg)
        else:
            LOGGER.warning("-> %s", log_msg)

    if "manifest_path" in manifest:
        LOGGER.info("Manifest: %s", manifest["manifest_path"])


if __name__ == "__main__":
    main()
