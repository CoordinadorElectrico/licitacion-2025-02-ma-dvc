#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional
import re


LOGGER = logging.getLogger("ma_pipeline")

PERIOD_RE = re.compile(r"^(?P<y>\d{4})[-_/]?(?P<m>\d{2})$")
YYYYMM_RE = re.compile(r"^(?P<y>\d{4})(?P<m>\d{2})$")
YYMM_RE = re.compile(r"^(?P<yy>\d{2})(?P<mm>\d{2})$")


@dataclass(frozen=True)
class PipelineStep:
    name: str
    script: Path
    args: List[str]
    role: str
    required: bool = True


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def find_project_root(start: Path) -> Path:
    start = start.resolve()

    for path in [start] + list(start.parents):
        if (path / "src").is_dir():
            return path

    return start.parent


def period_ids(period: str) -> tuple[str, str]:
    value = period.strip()

    match = PERIOD_RE.match(value)
    if match:
        yyyy = match.group("y")
        mm = match.group("m")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    match = YYYYMM_RE.match(value)
    if match:
        yyyy = match.group("y")
        mm = match.group("m")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"{yyyy}{mm}", f"{yyyy[2:]}{mm}"

    match = YYMM_RE.match(value)
    if match:
        yy = match.group("yy")
        mm = match.group("mm")
        if not (1 <= int(mm) <= 12):
            raise ValueError(f"Mes inválido en periodo: {period}")
        return f"20{yy}{mm}", f"{yy}{mm}"

    raise ValueError(
        f"Formato de periodo no reconocido: '{period}'. Usa 'YYYY-MM', 'YYYYMM' o 'YYMM'."
    )


def load_json(path: Path) -> Dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"No existe archivo JSON: {path}")

    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise ValueError(f"El archivo JSON está vacío: {path}")

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON inválido en {path}: {exc}") from exc

    if not isinstance(data, dict):
        raise ValueError(f"El JSON debe tener un objeto raíz: {path}")

    return data


def write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def run_step(
    *,
    python_exe: str,
    step: PipelineStep,
    repo_root: Path,
    dry_run: bool,
) -> Dict[str, Any]:
    if not step.script.exists():
        raise FileNotFoundError(f"No existe script requerido para pipeline: {step.script}")

    command = [python_exe, str(step.script), *step.args]

    LOGGER.info("------------------------------------------------------------")
    LOGGER.info("Paso: %s", step.name)
    LOGGER.info("Rol: %s", step.role)
    LOGGER.info("Comando: %s", " ".join(command))

    if dry_run:
        LOGGER.info("DRY RUN: no se ejecuta el paso.")
        return {
            "name": step.name,
            "role": step.role,
            "script": str(step.script),
            "command": command,
            "returncode": None,
            "status": "DRY_RUN",
            "started_at_utc": None,
            "finished_at_utc": None,
        }

    started_at = _utc_now_iso()

    result = subprocess.run(
        command,
        cwd=str(repo_root),
        text=True,
    )

    finished_at = _utc_now_iso()

    status = "OK" if result.returncode == 0 else "ERROR"

    step_result = {
        "name": step.name,
        "role": step.role,
        "script": str(step.script),
        "command": command,
        "returncode": result.returncode,
        "status": status,
        "started_at_utc": started_at,
        "finished_at_utc": finished_at,
    }

    if result.returncode != 0:
        raise RuntimeError(
            f"Falló paso del pipeline: {step.name} | returncode={result.returncode}"
        )

    LOGGER.info("Paso OK: %s", step.name)
    return step_result


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Pipeline MA para Licitación 2025/02. "
            "Flujo productivo v0.2.0: CMg 15min -> MAi 15min -> reporte MA 15min."
        )
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--periodo", type=str, help="Periodo 'YYYY-MM' o 'YYYYMM' (ej: 2026-02).")
    group.add_argument("--yymm", type=str, help="YYMM directo (ej: 2602).")

    parser.add_argument(
        "--config",
        type=str,
        default=None,
        help="Ruta a config/cmg_extract.json. Default: <repo>/config/cmg_extract.json",
    )
    parser.add_argument(
        "--methodology-config",
        type=str,
        default=None,
        help="Ruta a config/calculation_methodology.json. Default: <repo>/config/calculation_methodology.json",
    )
    parser.add_argument(
        "--include-legacy-1h",
        action="store_true",
        help=(
            "Ejecuta además agregar_cmg_a_horario.py como salida legacy/diagnóstico. "
            "No forma parte del cálculo productivo v0.2.0."
        ),
    )
    parser.add_argument(
        "--skip-extract",
        action="store_true",
        help="Omite extraer_cmg_barras.py. Usar solo si los CMg 15min ya existen.",
    )
    parser.add_argument(
        "--skip-mai",
        action="store_true",
        help="Omite calcular_mai_15min.py. Usar solo si los MAi 15min ya existen.",
    )
    parser.add_argument(
        "--skip-report",
        action="store_true",
        help="Omite generar_reporte_ma_excel.py.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Muestra los pasos sin ejecutarlos.",
    )
    parser.add_argument(
        "--python-exe",
        type=str,
        default=sys.executable,
        help="Ejecutable Python a usar. Default: el Python activo.",
    )
    parser.add_argument(
        "--log-level",
        type=str,
        default="INFO",
        help="DEBUG, INFO, WARNING, ERROR.",
    )

    return parser


def main() -> None:
    args = build_arg_parser().parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    script_path = Path(__file__).resolve()
    repo_root = find_project_root(script_path.parent)

    periodo_input = args.yymm.strip() if args.yymm else args.periodo.strip()
    yyyymm, yymm = period_ids(periodo_input)

    cmg_config_path = (
        Path(args.config).resolve()
        if args.config
        else (repo_root / "config" / "cmg_extract.json").resolve()
    )
    methodology_config_path = (
        Path(args.methodology_config).resolve()
        if args.methodology_config
        else (repo_root / "config" / "calculation_methodology.json").resolve()
    )

    cmg_config = load_json(cmg_config_path)
    methodology_config = load_json(methodology_config_path)

    methodology_id = (
        methodology_config.get("methodology", {}).get("methodology_id")
        or "ma_dvc_15min_valoriza_luego_agrega"
    )

    steps_dir = repo_root / "src" / "licitacion_2025_02" / "steps"

    common_args = [
        "--periodo",
        f"{yyyymm[:4]}-{yyyymm[4:6]}",
        "--log-level",
        args.log_level,
    ]

    config_args = [
        "--config",
        str(cmg_config_path),
    ]

    methodology_args = [
        "--methodology-config",
        str(methodology_config_path),
    ]

    steps: List[PipelineStep] = []

    if not args.skip_extract:
        steps.append(
            PipelineStep(
                name="extraer_cmg_barras",
                script=steps_dir / "extraer_cmg_barras.py",
                args=[*common_args, *config_args],
                role="Extrae CMg quinceminutal por barra de oferta.",
            )
        )

    if args.include_legacy_1h:
        steps.append(
            PipelineStep(
                name="agregar_cmg_a_horario_legacy",
                script=steps_dir / "agregar_cmg_a_horario.py",
                args=[*common_args, *config_args],
                role=(
                    "Genera CMg horario promedio solo como salida legacy/diagnóstico. "
                    "No alimenta el cálculo productivo MA/DVC v0.2.0."
                ),
            )
        )

    if not args.skip_mai:
        steps.append(
            PipelineStep(
                name="calcular_mai_15min",
                script=steps_dir / "calcular_mai_15min.py",
                args=[*common_args, *config_args, *methodology_args],
                role="Calcula MAi productivo con granularidad quinceminutal.",
            )
        )

    if not args.skip_report:
        steps.append(
            PipelineStep(
                name="generar_reporte_ma_excel",
                script=steps_dir / "generar_reporte_ma_excel.py",
                args=[*common_args, *config_args, *methodology_args],
                role="Genera reporte MA con vista quinceminutal y referencia MAi 15min.",
            )
        )

    if not steps:
        raise ValueError("No hay pasos para ejecutar. Revisa flags --skip-*.")

    reports_dir = Path(
        cmg_config.get("paths", {}).get("reports_dir", "reports")
    )
    if not reports_dir.is_absolute():
        reports_dir = (repo_root / reports_dir).resolve()

    manifest_path = (
        reports_dir
        / "ma"
        / yyyymm
        / f"procesar_cmg_pipeline__{yyyymm}__manifest.json"
    ).resolve()

    LOGGER.info("Pipeline MA v0.2.0")
    LOGGER.info("Repo root: %s", repo_root)
    LOGGER.info("Periodo: %s", yyyymm)
    LOGGER.info("Metodología: %s", methodology_id)
    LOGGER.info("Python: %s", args.python_exe)
    LOGGER.info("Config CMg: %s", cmg_config_path)
    LOGGER.info("Config metodología: %s", methodology_config_path)
    LOGGER.info("Include legacy 1h: %s", args.include_legacy_1h)
    LOGGER.info("Dry run: %s", args.dry_run)

    started_at = _utc_now_iso()
    results: List[Dict[str, Any]] = []

    try:
        for step in steps:
            results.append(
                run_step(
                    python_exe=args.python_exe,
                    step=step,
                    repo_root=repo_root,
                    dry_run=args.dry_run,
                )
            )

        status = "OK" if not args.dry_run else "DRY_RUN"

    except Exception as exc:
        status = "ERROR"
        manifest = {
            "created_at_utc": _utc_now_iso(),
            "started_at_utc": started_at,
            "finished_at_utc": _utc_now_iso(),
            "status": status,
            "error": str(exc),
            "yyyymm": yyyymm,
            "yymm": yymm,
            "methodology": {
                "methodology_id": methodology_id,
                "source_granularity": "15min",
                "productive_ma_granularity": "15min",
                "legacy_1h_executed": args.include_legacy_1h,
            },
            "configs": {
                "cmg_extract": str(cmg_config_path),
                "calculation_methodology": str(methodology_config_path),
            },
            "steps": results,
        }
        write_json(manifest_path, manifest)
        LOGGER.error("Pipeline falló. Manifest escrito en: %s", manifest_path)
        raise

    manifest = {
        "created_at_utc": _utc_now_iso(),
        "started_at_utc": started_at,
        "finished_at_utc": _utc_now_iso(),
        "status": status,
        "yyyymm": yyyymm,
        "yymm": yymm,
        "methodology": {
            "methodology_id": methodology_id,
            "source_granularity": "15min",
            "productive_ma_granularity": "15min",
            "report_role": "reporte_ma_quinceminutal",
            "legacy_1h_executed": args.include_legacy_1h,
            "productive_flow": [
                "extraer_cmg_barras.py",
                "calcular_mai_15min.py",
                "generar_reporte_ma_excel.py",
            ],
            "legacy_flow_optional": [
                "agregar_cmg_a_horario.py"
            ],
        },
        "configs": {
            "cmg_extract": str(cmg_config_path),
            "calculation_methodology": str(methodology_config_path),
        },
        "steps": results,
        "outputs": {
            "pipeline_manifest": str(manifest_path),
            "ma_report_dir": str((reports_dir / "ma" / yyyymm).resolve()),
        },
    }

    write_json(manifest_path, manifest)

    LOGGER.info("Pipeline MA terminado correctamente.")
    LOGGER.info("Manifest pipeline: %s", manifest_path)


if __name__ == "__main__":
    main()