"""Pruebas del escáner posicional de artefactos productivos."""

from __future__ import annotations

import csv
from pathlib import Path

from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.application.validation_scanners import scan_artifact_csv
from licitacion_2025_02.domain.artifacts import MAIntervalV2

ROOT = Path(__file__).resolve().parents[3]


def _write_rows(path: Path, count: int) -> None:
    fields = MAIntervalV2.csv_fields()
    row = {
        "schema_version": "2.0.0",
        "artifact_type": "ma_interval",
        "periodo": "202606",
        "fecha_operacional": "2026-06-01",
        "hora_operacional": "1",
        "cuarto_hora": "1",
        "hora_mes_operacional": "1",
        "intervalo_operacional": "20260601_01_1",
        "timestamp_referencia": "2026-06-01T00:00",
        "timestamp_referencia_ambigua": "false",
        "zona": "Z2",
        "barra_oferta": "A.JAHUEL",
        "tension_oferta_kv": "220",
        "cmg_usd_mwh": "50",
        "precio_energia_indexado_usd_mwh": "100",
        "pci_usd_mwh": "100",
        "pmme_usd_mwh": "86.072",
        "limite_inferior_usd_mwh": "25.8216",
        "limite_activacion_inferior_usd_mwh": "43.0360",
        "limite_activacion_superior_usd_mwh": "129.1080",
        "limite_superior_usd_mwh": "146.3224",
        "banda_ma": "central_sin_ajuste",
        "mai_usd_mwh": "0",
        "fuente_cmg": "cmg.csv",
        "metodologia_calculo": "metodo",
        "motor_calculo": "python_decimal",
    }
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(fields)
        serialized = [row[field] for field in fields]
        writer.writerows(serialized for _ in range(count))


def test_scanner_reads_positionally_and_samples_schema(tmp_path: Path) -> None:
    path = tmp_path / "ma.csv"
    _write_rows(path, 10_000)
    policy = load_project_configuration(ROOT).validation
    result = scan_artifact_csv(path, MAIntervalV2, policy)
    assert result.valid
    assert result.row_count == 10_000
    assert result.sampled_rows == policy.scan.sample_first_rows
    assert result.rows_per_second > 0


def test_scanner_rejects_wrong_width_without_silent_truncation(tmp_path: Path) -> None:
    path = tmp_path / "invalid.csv"
    path.write_text(";".join(MAIntervalV2.csv_fields()) + "\nsolo;dos\n", encoding="utf-8")
    policy = load_project_configuration(ROOT).validation
    result = scan_artifact_csv(path, MAIntervalV2, policy)
    assert not result.valid
    assert result.invalid_rows == 1
