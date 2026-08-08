"""Presupuesto sintético del escáner de controles formales."""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.application.validation_scanners import scan_artifact_csv
from licitacion_2025_02.domain.artifacts import MAIntervalV2

pytestmark = pytest.mark.performance
ROOT = Path(__file__).resolve().parents[2]


def test_validation_scanner_avoids_order_of_magnitude_regression(tmp_path: Path) -> None:
    fields = MAIntervalV2.csv_fields()
    values = [
        "2.0.0",
        "ma_interval",
        "202606",
        "2026-06-01",
        "1",
        "1",
        "1",
        "20260601_01_1",
        "2026-06-01T00:00",
        "false",
        "Z2",
        "A.JAHUEL",
        "220",
        "50",
        "100",
        "100",
        "86.072",
        "25.8216",
        "43.0360",
        "129.1080",
        "146.3224",
        "central_sin_ajuste",
        "0",
        "cmg.csv",
        "metodo",
        "python_decimal",
    ]
    path = tmp_path / "throughput.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(fields)
        writer.writerows(values for _ in range(50_000))
    policy = load_project_configuration(ROOT).validation
    result = scan_artifact_csv(path, MAIntervalV2, policy)
    assert result.valid
    assert result.rows_per_second >= policy.scan.min_rows_per_second
