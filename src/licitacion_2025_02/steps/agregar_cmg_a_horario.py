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

"""
LEGACY / DIAGNÓSTICO

Este script agrega CMg quinceminutal a resolución horaria mediante promedio simple.

A partir de la metodología objetivo v0.2.0, esta salida NO debe alimentar
el cálculo productivo del MA ni de la DVC.

Uso permitido:
- reproducir la línea base v0.1.0;
- generar comparación metodológica;
- revisar diferencias entre CMg horario promedio y cálculo quinceminutal;
- diagnóstico operativo.

La metodología productiva debe calcular MA y DVC a nivel 15 minutos y
consolidar a hora solo después de valorizar.
"""





LOGGER = logging.getLogger("cmg_hourly")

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


def resolve_path(root: Path, maybe_rel: str) -> Path:
    p = Path(maybe_rel)
    return (root / p).resolve() if not p.is_absolute() else p.resolve()


def load_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"No existe: {path}")
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"El JSON está vacío: {path}")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError(f"El JSON debe ser un objeto raíz: {path}")
    return data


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


def safe_filename(s: str) -> str:
    s = s.strip()
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s)


def to_float(x: Any) -> float:
    return float(str(x).strip())


def to_int(x: Any) -> int:
    return int(float(str(x).strip()))


@dataclass(frozen=True)
class HourKey:
    fecha: str
    hora: str


def convert_15min_file_to_hourly(
    input_path: Path,
    output_path: Path,
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
    decimals_cmg: int = 6,
    decimals_usd: int = 2,
    strict: bool = True,
) -> Dict[str, Any]:
    """
    Convierte un CSV CMg 15-min -> 1h agrupando por (FECHA, HORA).
    En modo estricto exige minutos [0,15,30,45] por cada hora.
    """
    required = {
        "nombre_barra", "tension", "FECHA", "HORA", "MINUTO",
        "CMg[CLP/KWh]", "CMg[USD/MWh]", "INTERVALO", "Cuarto de Hora",
        "nombre_barra_cmg", "USD",
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)

    rows_in = 0
    hours_out = 0

    with input_path.open("r", encoding=encoding, errors="replace", newline="") as f_in, \
         output_path.open("w", encoding=encoding, errors="replace", newline="") as f_out:

        reader = csv.DictReader(f_in, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer header: {input_path}")

        missing = required - set(reader.fieldnames)
        if missing:
            raise ValueError(f"Faltan columnas requeridas en {input_path.name}: {sorted(missing)}")

        out_fields = [
            "hora_correlativo",
            "nombre_barra",
            "tension",
            "FECHA",
            "HORA",
            "CMg[CLP/KWh]",
            "CMg[USD/MWh]",
            "nombre_barra_cmg",
            "USD",
        ]
        writer = csv.DictWriter(f_out, fieldnames=out_fields, delimiter=delimiter)
        writer.writeheader()

        current_key: Optional[HourKey] = None
        bucket: List[Dict[str, Any]] = []

        def flush_bucket(key: HourKey, items: List[Dict[str, Any]], hour_idx: int) -> None:
            nonlocal hours_out

            minutes = sorted(to_int(r["MINUTO"]) for r in items)
            if strict and (len(items) != 4 or minutes != [0, 15, 30, 45]):
                raise ValueError(
                    f"Hora incompleta o desordenada en {input_path.name} | "
                    f"FECHA={key.fecha} HORA={key.hora} | minutos={minutes} "
                    f"(se esperaban [0,15,30,45])"
                )

            cmg_clp_avg = sum(to_float(r["CMg[CLP/KWh]"]) for r in items) / len(items)
            cmg_usd_avg = sum(to_float(r["CMg[USD/MWh]"]) for r in items) / len(items)
            usd_avg = sum(to_float(r["USD"]) for r in items) / len(items)

            row0 = items[0]
            out_row = {
                "hora_correlativo": str(hour_idx),
                "nombre_barra": row0["nombre_barra"],
                "tension": row0["tension"],
                "FECHA": key.fecha,
                "HORA": key.hora,
                "CMg[CLP/KWh]": f"{cmg_clp_avg:.{decimals_cmg}f}",
                "CMg[USD/MWh]": f"{cmg_usd_avg:.{decimals_cmg}f}",
                "nombre_barra_cmg": row0["nombre_barra_cmg"],
                "USD": f"{usd_avg:.{decimals_usd}f}",
            }
            writer.writerow(out_row)
            hours_out += 1

        hour_counter = 0

        for row in reader:
            rows_in += 1
            key = HourKey(fecha=row["FECHA"], hora=row["HORA"])

            if current_key is None:
                current_key = key
                bucket = [row]
                continue

            if key == current_key:
                bucket.append(row)
                continue

            hour_counter += 1
            flush_bucket(current_key, bucket, hour_counter)

            current_key = key
            bucket = [row]

        if current_key is not None and bucket:
            hour_counter += 1
            flush_bucket(current_key, bucket, hour_counter)

    return {
        "input_path": str(input_path),
        "output_path": str(output_path),
        "rows_in": rows_in,
        "hours_out": hours_out,
        "created_at_utc": _utc_now_iso(),
    }


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Agrega CMg 15-min a horario usando el manifest del extractor."
    )
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--periodo", type=str, help="Periodo 'YYYY-MM' o 'YYYYMM' (ej: 2026-01).")
    g.add_argument("--yymm", type=str, help="YYMM directo (ej: 2601).")

    p.add_argument(
        "--config",
        type=str,
        default=None,
        help="Ruta config JSON. Default: <repo>/config/cmg_extract.json",
    )
    p.add_argument("--strict", action="store_true", help="Modo estricto (minutos 0/15/30/45 por hora).")
    p.add_argument("--non-strict", action="store_true", help="Permite horas incompletas (promedia lo que haya).")
    p.add_argument("--log-level", type=str, default="INFO", help="DEBUG, INFO, WARNING, ERROR")
    return p


def main() -> None:
    args = build_arg_parser().parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )
    
    LOGGER.warning(
    "Ejecución legacy: agregar_cmg_a_horario.py genera CMg horario promedio. "
    "Esta salida no debe alimentar la metodología productiva MA/DVC v0.2.0."
    )

    strict = True
    if args.non_strict:
        strict = False
    if args.strict:
        strict = True

    script_path = Path(__file__).resolve()
    repo_root = find_project_root(script_path.parent)

    config_path = Path(args.config).resolve() if args.config else (repo_root / "config" / "cmg_extract.json")
    cfg = load_json(config_path)
    LOGGER.info("Config cargado: %s", config_path)

    periodo_input = args.yymm.strip() if args.yymm else args.periodo.strip()
    yyyymm, yymm = period_ids(periodo_input)

    # Paths
    paths_cfg = cfg.get("paths") or {}
    processed_dir_cfg = paths_cfg.get("processed_dir", "data/processed")
    processed_dir = resolve_path(repo_root, processed_dir_cfg)

    # Config de entrada/salida
    input_cfg = cfg.get("input") or {}
    delimiter = input_cfg.get("delimiter", ";")
    encoding = input_cfg.get("encoding", "utf-8")

    output_cfg = cfg.get("output") or {}
    domain_subdir = str(output_cfg.get("domain_subdir", "ma")).strip()
    stage_15min = str(output_cfg.get("stage_subdir_15min", "15min")).strip()
    stage_1h = str(output_cfg.get("stage_subdir_1h", "1h")).strip()
    template_1h = str(output_cfg.get("template_1h", "cmg{yymm}_1h__{barra}__{tension}.csv")).strip()

    # Rutas según nueva estructura
    period_dir = (processed_dir / yyyymm / domain_subdir).resolve()
    manifest_path = (period_dir / stage_15min / f"cmg{yymm}_15min__manifest.json").resolve()
    manifest = load_json(manifest_path)

    hourly_dir = (period_dir / stage_1h).resolve()
    hourly_dir.mkdir(parents=True, exist_ok=True)

    decimals_cmg = 6
    decimals_usd = 2

    results: List[Dict[str, Any]] = []

    for t in manifest.get("targets", []):
        if t.get("status") == "EMPTY":
            LOGGER.warning("Saltando EMPTY: %s %s", t.get("barra"), t.get("tension"))
            continue

        in_path = Path(t["output_path"]).resolve()

        barra = safe_filename(str(t["barra"]))
        tension = safe_filename(str(int(t["tension"])))
        out_name = template_1h.format(yymm=yymm, barra=barra, tension=tension)
        out_path = (hourly_dir / out_name).resolve()

        LOGGER.info("Convirtiendo: %s -> %s", in_path.name, out_path.name)

        res = convert_15min_file_to_hourly(
            input_path=in_path,
            output_path=out_path,
            delimiter=delimiter,
            encoding=encoding,
            decimals_cmg=decimals_cmg,
            decimals_usd=decimals_usd,
            strict=strict,
        )
        results.append(res)

    hourly_manifest = {
        "created_at_utc": _utc_now_iso(),
        "source_manifest": str(manifest_path),
        "output_dir": str(hourly_dir),
        "strict": strict,
        "files": results,
    }

    hourly_manifest_path = (hourly_dir / f"cmg{yymm}_1h__manifest.json").resolve()
    hourly_manifest_path.write_text(
        json.dumps(hourly_manifest, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    LOGGER.info("OK | hourly manifest: %s", hourly_manifest_path)


if __name__ == "__main__":
    main()