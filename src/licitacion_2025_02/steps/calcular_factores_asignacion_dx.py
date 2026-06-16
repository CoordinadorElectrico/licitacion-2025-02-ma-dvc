#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import csv
import json
import logging
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple


LOGGER = logging.getLogger("dvc_factors_dx")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def find_project_root(start: Path) -> Path:
    start = start.resolve()
    for p in [start] + list(start.parents):
        if (p / "src").is_dir():
            return p
    return start.parent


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


def resolve_path(root: Path, maybe_rel: str) -> Path:
    p = Path(maybe_rel)
    return (root / p).resolve() if not p.is_absolute() else p.resolve()


def period_ids(period: str) -> tuple[str, str]:
    s = period.strip()

    m = PERIOD_RE.match(s)
    if m:
        yyyy = m.group("y")
        mm = m.group("m")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    m = YYYYMM_RE.match(s)
    if m:
        yyyy = m.group("y")
        mm = m.group("m")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    m = YYMM_RE.match(s)
    if m:
        yy = m.group("yy")
        mm = m.group("mm")
        return f"20{yy}{mm}", f"{yy}{mm}"

    raise ValueError(f"Periodo no reconocido: {period}")


def normalize(value: Any) -> str:
    return str(value).strip().upper()


def normalize_header(value: str) -> str:
    """
    Normaliza encabezados:
    - quita BOM
    - quita acentos
    - pasa a minúscula
    - reemplaza separadores por underscore
    """
    s = str(value).replace("\ufeff", "").strip()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = s.lower()
    s = re.sub(r"[^a-z0-9]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s


def open_text_file(path: Path, encoding: str):
    """
    Usa utf-8-sig para absorber BOM cuando corresponde.
    """
    enc = "utf-8-sig" if encoding.lower().replace("_", "-") == "utf-8" else encoding
    return path.open("r", encoding=enc, errors="replace", newline="")


def write_csv(path: Path, fieldnames: List[str], rows: List[Dict[str, Any]], delimiter: str = ";") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter=delimiter)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def load_master(path: Path, delimiter: str = ";") -> List[Dict[str, str]]:
    with open_text_file(path, "utf-8") as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado del maestro: {path}")

        normalized_fieldnames = {normalize_header(x): x for x in reader.fieldnames}
        required = {"nombre_corto", "zona_licitacion", "metodo_asignacion"}
        missing = required - set(normalized_fieldnames)
        if missing:
            raise ValueError(
                f"Faltan columnas en maestro: {sorted(missing)} | "
                f"encabezados detectados={reader.fieldnames}"
            )

        rows: List[Dict[str, str]] = []
        for row in reader:
            rows.append({
                "nombre_corto": str(row[normalized_fieldnames["nombre_corto"]]).strip(),
                "zona_licitacion": str(row[normalized_fieldnames["zona_licitacion"]]).strip(),
                "metodo_asignacion": str(row[normalized_fieldnames["metodo_asignacion"]]).strip(),
            })
        return rows


def calcular_factores_dx(
    master_rows: List[Dict[str, str]],
    asignacion_dx_path: Path,
    output_factors_path: Path,
    *,
    delimiter: str = ";",
    encoding: str = "utf-8",
    suministrador_objetivo: str = "ENEL_GENERACION",
    codigo_cne_prefix: str = "2025/02",
    summary_path: Path | None = None,
    manifest_path: Path | None = None,
) -> Dict[str, Any]:
    if not asignacion_dx_path.exists():
        raise FileNotFoundError(f"No existe archivo Asignacion DX: {asignacion_dx_path}")

    denominador: Dict[str, float] = {}
    numerador: Dict[str, float] = {}

    with open_text_file(asignacion_dx_path, encoding) as f:
        reader = csv.DictReader(f, delimiter=delimiter)
        if reader.fieldnames is None:
            raise ValueError(f"No se pudo leer encabezado de Asignacion DX: {asignacion_dx_path}")

        normalized_fieldnames = {normalize_header(x): x for x in reader.fieldnames}

        required = {"grupbalance", "suministrador", "codigo_cne", "energia_kwh"}
        missing = required - set(normalized_fieldnames)
        if missing:
            raise ValueError(
                f"Faltan columnas en Asignacion DX: {sorted(missing)} | "
                f"encabezados detectados={reader.fieldnames}"
            )

        col_grupbalance = normalized_fieldnames["grupbalance"]
        col_suministrador = normalized_fieldnames["suministrador"]
        col_codigo_cne = normalized_fieldnames["codigo_cne"]
        col_energia_kwh = normalized_fieldnames["energia_kwh"]

        for row in reader:
            grupbalance = str(row.get(col_grupbalance, "")).strip()
            if not grupbalance:
                continue

            energia_raw = str(row.get(col_energia_kwh, "0")).strip() or "0"
            energia = float(energia_raw)

            denominador[grupbalance] = denominador.get(grupbalance, 0.0) + energia

            suministrador = normalize(row.get(col_suministrador, ""))
            codigo_cne = str(row.get(col_codigo_cne, "")).strip()

            if suministrador == suministrador_objetivo and codigo_cne.startswith(codigo_cne_prefix):
                numerador[grupbalance] = numerador.get(grupbalance, 0.0) + energia

    rows_out: List[Dict[str, Any]] = []
    directos = 0
    asignacion_dx = 0
    sin_denominador: List[str] = []

    for row in master_rows:
        nombre_corto = str(row["nombre_corto"]).strip()
        zona = str(row["zona_licitacion"]).strip()
        metodo = normalize(row["metodo_asignacion"])

        if metodo == "DIRECTO":
            factor = 1.0
            energia_total = ""
            energia_licitacion = ""
            estado = "DIRECTO_100"
            directos += 1

        elif metodo == "ASIGNACION_DX":
            grupbalance = nombre_corto
            total = denominador.get(grupbalance, 0.0)
            lic = numerador.get(grupbalance, 0.0)

            if total <= 0:
                factor = 0.0
                estado = "SIN_DENOMINADOR"
                sin_denominador.append(grupbalance)
            else:
                factor = lic / total
                estado = "OK"

            energia_total = f"{total:.12f}"
            energia_licitacion = f"{lic:.12f}"
            asignacion_dx += 1

        else:
            raise ValueError(f"Método de asignación no reconocido: {metodo}")

        rows_out.append({
            "nombre_corto": nombre_corto,
            "zona_licitacion": zona,
            "metodo_asignacion": metodo,
            "energia_total_kwh_dx": energia_total,
            "energia_licitacion_2025_02_kwh": energia_licitacion,
            "factor_licitacion_2025_02": f"{factor:.12f}",
            "estado": estado,
        })

    rows_out.sort(key=lambda x: (x["zona_licitacion"], x["nombre_corto"]))

    write_csv(
        output_factors_path,
        [
            "nombre_corto",
            "zona_licitacion",
            "metodo_asignacion",
            "energia_total_kwh_dx",
            "energia_licitacion_2025_02_kwh",
            "factor_licitacion_2025_02",
            "estado",
        ],
        rows_out,
        delimiter=delimiter,
    )

    summary = {
        "created_at_utc": _utc_now_iso(),
        "archivo_asignacion_dx": str(asignacion_dx_path),
        "propietarios_total": len(rows_out),
        "propietarios_directos": directos,
        "propietarios_asignacion_dx": asignacion_dx,
        "grupbalance_sin_denominador": sorted(set(sin_denominador)),
    }

    if summary_path:
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "inputs": {
            "master": "inputs/master/dvc/propietarios_objetivo_licitacion_2025_02.csv",
            "asignacion_dx": str(asignacion_dx_path),
        },
        "output": {
            "factores": str(output_factors_path),
            "summary": str(summary_path) if summary_path else None,
        },
    }

    if manifest_path:
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    return {"summary": summary, "manifest": manifest}


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Calcula factores mensuales de asignación DX para DVC.")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--periodo", type=str, help="Periodo YYYY-MM o YYYYMM")
    g.add_argument("--yymm", type=str, help="Periodo YYMM")

    p.add_argument("--config", type=str, default=None, help="Ruta config JSON.")
    p.add_argument("--log-level", type=str, default="INFO", help="DEBUG, INFO, WARNING, ERROR")
    return p


def main() -> None:
    args = build_arg_parser().parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    periodo_input = args.yymm.strip() if args.yymm else args.periodo.strip()
    yyyymm, yymm = period_ids(periodo_input)

    repo_root = find_project_root(Path(__file__).resolve().parent)
    config_path = Path(args.config).resolve() if args.config else (repo_root / "config" / "dvc_transform_retiros.json")
    cfg = load_json(config_path)

    paths_cfg = cfg.get("paths") or {}
    processed_dir = resolve_path(repo_root, paths_cfg.get("processed_dir", "data/processed"))
    inputs_master_dir = resolve_path(repo_root, paths_cfg.get("inputs_master_dir", "inputs/master"))
    inputs_monthly_dir = resolve_path(repo_root, paths_cfg.get("inputs_monthly_dir", "inputs/monthly"))

    input_cfg = cfg.get("input") or {}
    owners_master_subdir = str(input_cfg.get("owners_master_subdir", "dvc")).strip()
    owners_master_filename = str(
        input_cfg.get("owners_master_filename", "propietarios_objetivo_licitacion_2025_02.csv")
    ).strip()
    asignacion_dx_monthly_subdir = str(input_cfg.get("asignacion_dx_monthly_subdir", "dvc/asignacion_dx")).strip()
    asignacion_dx_filename_template = str(input_cfg.get("asignacion_dx_filename_template", "Asignacion DX {yymm}Def.csv")).strip()
    delimiter = str(input_cfg.get("delimiter", ";"))
    encoding = str(input_cfg.get("encoding", "utf-8"))
    suministrador_objetivo = str(input_cfg.get("suministrador_objetivo", "ENEL_GENERACION")).strip()
    codigo_cne_prefix = str(input_cfg.get("codigo_cne_prefix", "2025/02")).strip()

    output_cfg = cfg.get("output") or {}
    domain_subdir = str(output_cfg.get("domain_subdir", "dvc")).strip()
    stage_subdir_asignacion = str(output_cfg.get("stage_subdir_asignacion", "asignacion")).strip()
    factors_filename = str(output_cfg.get("factors_filename_template", "factores_asignacion_dx__{yyyymm}.csv")).format(yyyymm=yyyymm)
    factors_summary_filename = str(output_cfg.get("factors_summary_filename_template", "factores_asignacion_dx__{yyyymm}__resumen.json")).format(yyyymm=yyyymm)
    factors_manifest_filename = str(output_cfg.get("factors_manifest_filename_template", "factores_asignacion_dx__{yyyymm}__manifest.json")).format(yyyymm=yyyymm)

    master_path = (inputs_master_dir / owners_master_subdir / owners_master_filename).resolve()
    asignacion_dx_path = (
        inputs_monthly_dir / yyyymm / Path(asignacion_dx_monthly_subdir) / asignacion_dx_filename_template.format(yymm=yymm)
    ).resolve()

    output_dir = (processed_dir / yyyymm / domain_subdir / stage_subdir_asignacion).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    factors_path = output_dir / factors_filename
    summary_path = output_dir / factors_summary_filename
    manifest_path = output_dir / factors_manifest_filename

    LOGGER.info("Maestro: %s", master_path)
    LOGGER.info("Asignacion DX: %s", asignacion_dx_path)

    master_rows = load_master(master_path, delimiter=delimiter)

    result = calcular_factores_dx(
        master_rows=master_rows,
        asignacion_dx_path=asignacion_dx_path,
        output_factors_path=factors_path,
        delimiter=delimiter,
        encoding=encoding,
        suministrador_objetivo=suministrador_objetivo,
        codigo_cne_prefix=codigo_cne_prefix,
        summary_path=summary_path,
        manifest_path=manifest_path,
    )
    LOGGER.info("Archivo factores: %s", factors_path)
    LOGGER.info("Archivo resumen: %s", summary_path)
    LOGGER.info("Archivo manifest: %s", manifest_path)
    LOGGER.info("Factores DX OK")
    LOGGER.info("Resumen: %s", result["summary"])


if __name__ == "__main__":
    main()