#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


LOGGER = logging.getLogger("cmg_extract")


@dataclass(frozen=True)
class Target:
    barra: str
    tension: int


@dataclass
class WriterState:
    target: Target
    path: Path
    fh: Any
    writer: csv.DictWriter
    rows: int = 0


PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def find_project_root(start: Path) -> Path:
    """
    Busca hacia arriba un directorio que contenga 'src/'.
    Esto permite ejecutar desde cualquier working directory.
    """
    start = start.resolve()
    for p in [start] + list(start.parents):
        if (p / "src").is_dir():
            return p
    return start.parent


def load_config_json(config_path: Path) -> Dict[str, Any]:
    if not config_path.exists():
        raise FileNotFoundError(f"No existe el archivo de configuración: {config_path}")

    text = config_path.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"El archivo de configuración está vacío: {config_path}")

    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("El config JSON debe ser un objeto (dict) en la raíz.")
    return data


def resolve_path(root: Path, maybe_rel: str) -> Path:
    p = Path(maybe_rel)
    return (root / p).resolve() if not p.is_absolute() else p.resolve()


def period_ids(period: str) -> tuple[str, str]:
    """
    Devuelve:
      - yyyymm para carpetas  -> '202601'
      - yymm   para archivos  -> '2601'

    Acepta:
      - '2026-01'
      - '202601'
      - '2601'
    """
    s = period.strip()

    m = PERIOD_RE.match(s)
    if m:
        yyyy = m.group("y")
        mm = m.group("m")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    m = YYYYMM_RE.match(s)
    if m:
        yyyy = m.group("y")
        mm = m.group("m")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    m = YYMM_RE.match(s)
    if m:
        yy = m.group("yy")
        mm = m.group("mm")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"20{yy}{mm}", f"{yy}{mm}"

    raise ValueError(
        f"Formato de periodo no reconocido: '{period}'. Usa 'YYYY-MM', 'YYYYMM' o 'YYMM'."
    )


def normalize_barra(value: str) -> str:
    return value.strip().upper()


def normalize_tension(value: str) -> str:
    """
    Normaliza tensión a string de entero (ej: '220', '220.0' -> '220').
    """
    v = value.strip()
    try:
        if "." in v:
            v = str(int(float(v)))
        else:
            v = str(int(v))
    except ValueError:
        v = value.strip()
    return v


def safe_filename(s: str) -> str:
    """
    Sanitiza para nombre de archivo cross-platform.
    Mantiene letras, números, '.', '-', '_' y reemplaza lo demás por '_'.
    """
    s = s.strip()
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s)


def base_from_input_filename(input_path: Path) -> str:
    """
    'cmg2601_15min_formateado.csv' -> 'cmg2601_15min'
    """
    stem = input_path.stem
    return re.sub(r"_formateado$", "", stem, flags=re.IGNORECASE)


def parse_targets_from_cli(items: Optional[List[str]]) -> List[Target]:
    """
    --target 'A.JAHUEL:220' (repetible)
    """
    if not items:
        return []

    out: List[Target] = []
    for raw in items:
        if ":" not in raw:
            raise ValueError(
                f"Target inválido '{raw}'. Usa formato 'BARRA:TENSION' (ej: A.JAHUEL:220)."
            )
        barra, tension = raw.split(":", 1)
        barra = barra.strip()
        tension = tension.strip()

        if not barra:
            raise ValueError(f"Target inválido '{raw}': barra vacía.")

        try:
            t_int = int(float(tension))
        except ValueError as e:
            raise ValueError(f"Target inválido '{raw}': tensión no numérica.") from e

        out.append(Target(barra=barra, tension=t_int))

    return out


def extract_cmg_targets(
    input_path: Path,
    output_dir: Path,
    targets: List[Target],
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
    output_template: str = "{base}__{barra}__{tension}.csv",
    drop_empty: bool = False,
    write_manifest: bool = True,
) -> Dict[str, Any]:
    """
    Lee 1 vez el CSV y escribe 1 CSV por target (barra+tensión).
    Retorna un dict manifest con conteos y rutas.
    """
    if not input_path.exists():
        raise FileNotFoundError(f"No existe el archivo de entrada: {input_path}")

    if not targets:
        raise ValueError("No se especificaron targets. Define 'targets' en el config o usa --target ...")

    output_dir.mkdir(parents=True, exist_ok=True)

    key_to_target: Dict[Tuple[str, str], Target] = {
        (normalize_barra(t.barra), str(int(t.tension))): t for t in targets
    }

    writers: Dict[Tuple[str, str], WriterState] = {}

    with input_path.open("r", encoding=encoding, errors="replace", newline="") as f_in:
        reader = csv.DictReader(f_in, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError("El CSV no tiene encabezado o no se pudo leer correctamente.")

        fieldnames = list(reader.fieldnames)

        required = {"nombre_barra", "tension"}
        missing = required - set(fieldnames)
        if missing:
            raise ValueError(f"Faltan columnas requeridas en el CSV: {sorted(missing)}")

        # Precrear outputs (header siempre), para evitar archivos 0 bytes
        for (_, _), t in key_to_target.items():
            barra_safe = safe_filename(t.barra)
            tension_safe = safe_filename(str(int(t.tension)))

            out_name = output_template.format(
                base=base_from_input_filename(input_path),
                barra=barra_safe,
                tension=tension_safe,
            )
            out_path = (output_dir / out_name).resolve()

            fh = out_path.open("w", encoding=encoding, errors="replace", newline="")
            writer = csv.DictWriter(fh, fieldnames=fieldnames, delimiter=delimiter)
            writer.writeheader()

            writers[(normalize_barra(t.barra), str(int(t.tension)))] = WriterState(
                target=t,
                path=out_path,
                fh=fh,
                writer=writer,
                rows=0,
            )

        total_rows = 0
        matched_rows = 0

        for row in reader:
            total_rows += 1
            k = (
                normalize_barra(row.get("nombre_barra", "")),
                normalize_tension(row.get("tension", "")),
            )
            st = writers.get(k)
            if st is None:
                continue

            st.writer.writerow(row)
            st.rows += 1
            matched_rows += 1

    for st in writers.values():
        try:
            st.fh.close()
        except Exception:
            pass

    if drop_empty:
        for st in writers.values():
            if st.rows == 0 and st.path.exists():
                st.path.unlink(missing_ok=True)

    manifest: Dict[str, Any] = {
        "created_at_utc": _utc_now_iso(),
        "input": str(input_path),
        "output_dir": str(output_dir),
        "total_rows_read": total_rows,
        "total_rows_matched": matched_rows,
        "targets": [
            {
                "barra": st.target.barra,
                "tension": int(st.target.tension),
                "rows_written": st.rows,
                "output_path": str(st.path),
                "status": "OK" if st.rows > 0 else "EMPTY",
            }
            for st in writers.values()
        ],
    }

    if write_manifest:
        manifest_path = output_dir / f"{base_from_input_filename(input_path)}__manifest.json"
        with manifest_path.open("w", encoding="utf-8") as f:
            json.dump(manifest, f, ensure_ascii=False, indent=2)
        manifest["manifest_path"] = str(manifest_path)

    return manifest


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Extrae CMg por barra+tensión desde un CSV 15-min en una sola pasada."
    )
    p.add_argument(
        "--config",
        type=str,
        default=None,
        help="Ruta al config JSON (por defecto: <repo>/config/cmg_extract.json).",
    )

    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--periodo", type=str, help="Periodo 'YYYY-MM' o 'YYYYMM' (ej: 2026-01).")
    g.add_argument("--yymm", type=str, help="YYMM directo (ej: 2601).")

    p.add_argument(
        "--target",
        action="append",
        default=None,
        help="Target 'BARRA:TENSION' (repetible). Si se usa, sobreescribe targets del config.",
    )

    p.add_argument("--raw-dir", type=str, default=None, help="Override del directorio raw.")
    p.add_argument("--processed-dir", type=str, default=None, help="Override del directorio processed.")
    p.add_argument("--log-level", type=str, default="INFO", help="DEBUG, INFO, WARNING, ERROR")

    return p


def main() -> None:
    args = build_arg_parser().parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    script_path = Path(__file__).resolve()
    repo_root = find_project_root(script_path.parent)

    default_config = repo_root / "config" / "cmg_extract.json"
    config_path = Path(args.config).resolve() if args.config else default_config
    config = load_config_json(config_path)
    LOGGER.info("Config cargado: %s", config_path)

    periodo_input = args.yymm.strip() if args.yymm else args.periodo.strip()
    yyyymm, yymm = period_ids(periodo_input)

    # Paths
    paths_cfg = config.get("paths") or {}
    raw_dir_cfg = paths_cfg.get("raw_dir", "data/raw")
    processed_dir_cfg = paths_cfg.get("processed_dir", "data/processed")

    raw_dir = resolve_path(repo_root, args.raw_dir) if args.raw_dir else resolve_path(repo_root, raw_dir_cfg)
    processed_dir = resolve_path(repo_root, args.processed_dir) if args.processed_dir else resolve_path(repo_root, processed_dir_cfg)

    # Input settings
    input_cfg = config.get("input") or {}
    raw_subdir_cmg = str(input_cfg.get("raw_subdir_cmg", "cmg")).strip()
    pattern = input_cfg.get("pattern", "cmg{yymm}_15min_formateado.csv")
    delimiter = input_cfg.get("delimiter", ";")
    encoding = input_cfg.get("encoding", "utf-8")

    input_name = pattern.format(yymm=yymm)
    input_path = (raw_dir / yyyymm / raw_subdir_cmg / input_name).resolve()

    # Output settings
    output_cfg = config.get("output") or {}
    domain_subdir = str(output_cfg.get("domain_subdir", "ma")).strip()
    stage_15min = str(output_cfg.get("stage_subdir_15min", "15min")).strip()
    output_template = output_cfg.get("template_15min", "{base}__{barra}__{tension}.csv")
    drop_empty = bool(output_cfg.get("drop_empty", False))
    write_manifest = bool(output_cfg.get("write_manifest", True))

    final_output_dir = (processed_dir / yyyymm / domain_subdir / stage_15min).resolve()

    # Targets: CLI override > config
    targets_cli = parse_targets_from_cli(args.target)
    if targets_cli:
        targets = targets_cli
        LOGGER.info("Targets desde CLI: %s", [(t.barra, t.tension) for t in targets])
    else:
        targets_cfg = config.get("targets") or []
        targets: List[Target] = []
        for t in targets_cfg:
            try:
                targets.append(Target(barra=str(t["barra"]), tension=int(float(t["tension"]))))
            except Exception as e:
                raise ValueError(f"Target inválido en config: {t} ({e})") from e
        LOGGER.info("Targets desde config: %s", [(t.barra, t.tension) for t in targets])

    manifest = extract_cmg_targets(
        input_path=input_path,
        output_dir=final_output_dir,
        targets=targets,
        delimiter=delimiter,
        encoding=encoding,
        output_template=output_template,
        drop_empty=drop_empty,
        write_manifest=write_manifest,
    )

    LOGGER.info("Leídas: %s | Matcheadas: %s", manifest["total_rows_read"], manifest["total_rows_matched"])
    for t in manifest["targets"]:
        LOGGER.info("-> %s %s kV | filas=%s | %s", t["barra"], t["tension"], t["rows_written"], t["status"])
    if "manifest_path" in manifest:
        LOGGER.info("Manifest: %s", manifest["manifest_path"])


if __name__ == "__main__":
    main()