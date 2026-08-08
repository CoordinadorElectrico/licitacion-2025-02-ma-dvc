"""Extracción de métricas de rendimiento desde artefactos mensuales."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .monthly_workflow import MonthlyPaths


def _load_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _mapping(value: object) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def collect_performance_metrics(paths: MonthlyPaths) -> dict[str, Any]:
    """Consolida velocidades y motores declarados por los pasos voluminosos."""

    assigned = _load_json(paths.assigned_withdrawals_manifest)
    assigned_performance = _mapping(assigned.get("performance"))
    assigned_methodology = _mapping(assigned.get("methodology"))

    purchase = _load_json(paths.purchase_energy_manifest)
    purchase_metrics = _mapping(purchase.get("metrics"))
    purchase_methodology = _mapping(purchase.get("methodology"))

    dvc = _load_json(paths.dvc_summary)
    dvc_methodology = _mapping(dvc.get("methodology"))
    dvc_performance = _mapping(dvc_methodology.get("performance"))

    return {
        "assigned_withdrawals": {
            "engine": assigned_methodology.get("execution_engine"),
            "rows_per_second": assigned_performance.get("rows_per_second"),
            "elapsed_seconds": assigned_performance.get("elapsed_seconds"),
            "batch_rows": assigned_performance.get("batch_rows"),
            "io_buffer_bytes": assigned_performance.get("io_buffer_bytes"),
        },
        "purchase_point_energy": {
            "engine": purchase_methodology.get("routing_engine"),
            "z2_rows_per_second": purchase_metrics.get("filas_por_segundo_z2"),
            "z3_rows_per_second": purchase_metrics.get("filas_por_segundo_z3"),
            "z2_elapsed_seconds": purchase_metrics.get("segundos_procesamiento_z2"),
            "z3_elapsed_seconds": purchase_metrics.get("segundos_procesamiento_z3"),
            "audit_mode": purchase_metrics.get("modo_auditoria"),
        },
        "dvc": {
            "engine": dvc_performance.get("valuation_engine"),
            "validate_first_rows": dvc_performance.get("validate_first_rows"),
            "validate_every_rows": dvc_performance.get("validate_every_rows"),
        },
    }


__all__ = ["collect_performance_metrics"]
