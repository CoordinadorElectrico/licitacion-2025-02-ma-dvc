"""Invariantes arquitectónicos de los contratos canónicos de artefactos."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from licitacion_2025_02.domain.artifacts import ARTIFACT_MODELS

pytestmark = [pytest.mark.artifact, pytest.mark.architecture]


ROOT = Path(__file__).resolve().parents[2]


def test_artifact_models_have_versioned_schema_ids() -> None:
    for model_type in ARTIFACT_MODELS:
        assert model_type.schema_id.endswith("@2.0.0")
        assert model_type.csv_fields()[:2] == ("schema_version", "artifact_type")


def test_canonical_fields_are_snake_case_and_unique() -> None:
    pattern = re.compile(r"^[a-z][a-z0-9_]*$")
    for model_type in ARTIFACT_MODELS:
        fields = model_type.csv_fields()
        assert len(fields) == len(set(fields))
        assert all(pattern.fullmatch(field) for field in fields)


def test_generated_artifact_schemas_are_present() -> None:
    schema_dir = ROOT / "config" / "schemas" / "artifacts"
    paths = sorted(schema_dir.glob("*.schema.json"))
    assert len(paths) == len(ARTIFACT_MODELS)
    for path in paths:
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["x-schema-version"] == "2.0.0"
        assert payload["x-csv-column-order"][0:2] == [
            "schema_version",
            "artifact_type",
        ]


def test_no_duplicate_purchase_point_aliases_in_canonical_schemas() -> None:
    forbidden = {"Barra_Pto_Compra", "barra_pto_compra", "medida_3"}
    for model_type in ARTIFACT_MODELS:
        assert forbidden.isdisjoint(model_type.csv_fields())
