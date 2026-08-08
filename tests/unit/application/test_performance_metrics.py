"""Pruebas de consolidación de métricas desde artefactos mensuales."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import cast

from licitacion_2025_02.application.monthly_workflow import MonthlyPaths
from licitacion_2025_02.application.performance_metrics import collect_performance_metrics


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8", newline="\n")


def test_collects_phase8_hot_path_metrics(tmp_path: Path) -> None:
    assigned = tmp_path / "assigned.json"
    purchase = tmp_path / "purchase.json"
    dvc = tmp_path / "dvc.json"
    _write_json(
        assigned,
        {
            "methodology": {"execution_engine": "streaming_positional_v2"},
            "performance": {
                "rows_per_second": 128_369.0,
                "elapsed_seconds": 24.06,
                "batch_rows": 8_192,
                "io_buffer_bytes": 8 * 1024**2,
            },
        },
    )
    _write_json(
        purchase,
        {
            "methodology": {"routing_engine": "compiled_linear_routes_v1"},
            "metrics": {
                "filas_por_segundo_z2": 54_929.0,
                "filas_por_segundo_z3": 54_782.0,
                "segundos_procesamiento_z2": 20.76,
                "segundos_procesamiento_z3": 32.64,
                "modo_auditoria": "compact",
            },
        },
    )
    _write_json(
        dvc,
        {
            "methodology": {
                "performance": {
                    "valuation_engine": "compiled_modulation_decimal_v1",
                    "validate_first_rows": 32,
                    "validate_every_rows": 250_000,
                }
            }
        },
    )
    paths = cast(
        MonthlyPaths,
        SimpleNamespace(
            assigned_withdrawals_manifest=assigned,
            purchase_energy_manifest=purchase,
            dvc_summary=dvc,
        ),
    )

    metrics = collect_performance_metrics(paths)

    assigned_metrics = metrics["assigned_withdrawals"]
    assert assigned_metrics["engine"] == "streaming_positional_v2"
    assert assigned_metrics["rows_per_second"] == 128_369.0
    purchase_metrics = metrics["purchase_point_energy"]
    assert purchase_metrics["audit_mode"] == "compact"
    assert purchase_metrics["z3_rows_per_second"] == 54_782.0
    assert metrics["dvc"]["engine"] == "compiled_modulation_decimal_v1"


def test_missing_metrics_remain_explicitly_none(tmp_path: Path) -> None:
    paths = cast(
        MonthlyPaths,
        SimpleNamespace(
            assigned_withdrawals_manifest=tmp_path / "missing-assigned.json",
            purchase_energy_manifest=tmp_path / "missing-purchase.json",
            dvc_summary=tmp_path / "missing-dvc.json",
        ),
    )

    metrics = collect_performance_metrics(paths)

    assert metrics["assigned_withdrawals"]["rows_per_second"] is None
    assert metrics["purchase_point_energy"]["z2_rows_per_second"] is None
    assert metrics["dvc"]["engine"] is None
