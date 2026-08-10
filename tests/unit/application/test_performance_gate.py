"""Pruebas de los presupuestos de rendimiento de publicación."""

from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.application.performance_gate import (
    evaluate_performance_budget,
    load_performance_budget,
)

ROOT = Path(__file__).resolve().parents[3]


def _passing_metrics() -> dict[str, object]:
    return {
        "workflow_duration_seconds": 240.0,
        "stage_durations_seconds": {"dvc": 90.0},
        "performance": {
            "assigned_withdrawals": {"rows_per_second": 120_000.0},
            "purchase_point_energy": {
                "z2_rows_per_second": 55_000.0,
                "z3_rows_per_second": 54_000.0,
            },
        },
    }


def test_performance_budget_passes_realistic_phase8_metrics() -> None:
    config = load_performance_budget(ROOT / "config" / "performance" / "budgets.toml")

    report = evaluate_performance_budget(_passing_metrics(), config)

    assert report.passed
    assert all(check.status == "PASS" for check in report.checks)
    assert config.comparative_acceptance.core_workflow_duration_ratio_max == 1.0
    assert config.comparative_acceptance.immutable_total_duration_ratio_max == 1.0


def test_required_missing_metric_blocks_publication() -> None:
    config = load_performance_budget(ROOT / "config" / "performance" / "budgets.toml")
    metrics = _passing_metrics()
    performance = metrics["performance"]
    assert isinstance(performance, dict)
    performance.pop("assigned_withdrawals")

    report = evaluate_performance_budget(metrics, config)

    assert report.status == "FAIL"
    check = next(
        item for item in report.checks if item.rule_id == "assigned_withdrawals_throughput"
    )
    assert check.status == "MISSING"


def test_slow_workflow_blocks_publication() -> None:
    config = load_performance_budget(ROOT / "config" / "performance" / "budgets.toml")
    metrics = _passing_metrics()
    metrics["workflow_duration_seconds"] = 1_201.0

    report = evaluate_performance_budget(metrics, config)

    assert report.status == "FAIL"
    check = next(item for item in report.checks if item.rule_id == "full_workflow_duration")
    assert check.status == "FAIL"
