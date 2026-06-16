#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# Agrega la carpeta "src" al path para poder importar el paquete
SRC_ROOT = Path(__file__).resolve().parents[2]
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from licitacion_2025_02.steps import extraer_cmg_barras as step1_extract
from licitacion_2025_02.steps import agregar_cmg_a_horario as step2_hourly
from licitacion_2025_02.steps import generar_reporte_ma_excel as step3_report


LOGGER = logging.getLogger("cmg_pipeline")


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Pipeline CMg/MA: extracción 15min -> agregado 1h -> reporte Excel oficial."
    )
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--periodo", type=str, help="Periodo 'YYYY-MM' o 'YYYYMM' (ej: 2026-01).")
    g.add_argument("--yymm", type=str, help="YYMM directo (ej: 2601).")

    p.add_argument("--config", type=str, default=None, help="Ruta al archivo de configuración JSON.")
    p.add_argument("--strict", action="store_true", help="Agregación estricta (recomendada).")
    p.add_argument("--non-strict", action="store_true", help="Agregación no estricta (solo emergencia).")
    p.add_argument("--log-level", type=str, default="INFO", help="DEBUG, INFO, WARNING, ERROR")
    return p


def _run_step(mod, argv: list[str], title: str) -> None:
    LOGGER.info("=== %s ===", title)
    old_argv = sys.argv
    try:
        sys.argv = argv
        mod.main()
    finally:
        sys.argv = old_argv


def main() -> None:
    args = build_arg_parser().parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)s | %(message)s",
    )

    # Normaliza período para pasarlo igual a todos los scripts
    if args.yymm:
        periodo_arg = ["--yymm", args.yymm.strip()]
    else:
        periodo_arg = ["--periodo", args.periodo.strip()]

    # Paso 2: modo estricto por defecto
    strict_arg = ["--strict"]
    if args.non_strict:
        strict_arg = ["--non-strict"]
    elif args.strict:
        strict_arg = ["--strict"]

    # Config común para pasos que la soportan
    cfg_arg = ["--config", args.config] if args.config else []

    # Paso 1: extracción 15min
    _run_step(
        step1_extract,
        ["prog"] + cfg_arg + periodo_arg,
        "Paso 1/3: Extraer CMg (15min) por barra",
    )

    # Paso 2: 15min -> 1h
    _run_step(
        step2_hourly,
        ["prog"] + cfg_arg + periodo_arg + strict_arg,
        "Paso 2/3: Agregar a horario (1h)",
    )

    # Paso 3: reporte Excel oficial MA
    # Este script actualmente no necesita --config
    _run_step(
        step3_report,
        ["prog"] + periodo_arg,
        "Paso 3/3: Generar reporte Excel oficial (MA)",
    )

    LOGGER.info("=== PIPELINE OK ===")


if __name__ == "__main__":
    main()