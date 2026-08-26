"""Pruebas unitarias de las herramientas de baseline liberado v0.4.0."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from licitacion_2025_02.domain.artifacts import MAIntervalV2
from tools.baseline.capture_released_v040 import (
    PERIODS,
    ReleasedBaselineSelection,
    _capture_artifact,
)

pytestmark = pytest.mark.unit
ROOT = Path(__file__).resolve().parents[3]


def test_release_selection_freezes_exact_six_run_ids() -> None:
    path = ROOT / "tests/golden/2026S1/released_v0.4.0.selection.json"
    selection = ReleasedBaselineSelection.model_validate_json(path.read_bytes())

    assert tuple(selection.periods) == PERIODS
    assert selection.release.commit == "b8f9be75a58f9c6007941e202f001e7f74820c0e"
    assert all(item.run_id.startswith(f"{period}-") for period, item in selection.periods.items())


def test_selection_rejects_missing_period() -> None:
    path = ROOT / "tests/golden/2026S1/released_v0.4.0.selection.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    del payload["periods"]["202606"]

    with pytest.raises(ValueError, match="exactamente"):
        ReleasedBaselineSelection.model_validate(payload)


def test_canonical_artifact_digest_is_numeric_not_textual(tmp_path: Path) -> None:
    fields = MAIntervalV2.csv_fields()
    base = {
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
        "barra_oferta": "ALTO JAHUEL 220",
        "tension_oferta_kv": "220",
        "cmg_usd_mwh": "10.0",
        "precio_energia_indexado_usd_mwh": "99.0",
        "pci_usd_mwh": "25.0",
        "pmme_usd_mwh": "86.072",
        "limite_inferior_usd_mwh": "25.8216",
        "limite_activacion_inferior_usd_mwh": "43.036",
        "limite_activacion_superior_usd_mwh": "129.108",
        "limite_superior_usd_mwh": "146.3224",
        "banda_ma": "inferior_limitado",
        "mai_usd_mwh": "-74.0",
        "fuente_cmg": "fixture.csv",
        "metodologia_calculo": "fixture",
        "motor_calculo": "python_decimal",
    }
    first = tmp_path / "first.csv"
    second = tmp_path / "second.csv"
    for path, cmg in ((first, "10.0"), (second, "10.000")):
        row = dict(base)
        row["cmg_usd_mwh"] = cmg
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, delimiter=";")
            writer.writeheader()
            writer.writerow(row)

    first_capture = _capture_artifact(first, MAIntervalV2)
    second_capture = _capture_artifact(second, MAIntervalV2)

    assert first_capture.payload["sha256"] != second_capture.payload["sha256"]
    assert first_capture.payload["canonical_sha256"] == second_capture.payload["canonical_sha256"]
