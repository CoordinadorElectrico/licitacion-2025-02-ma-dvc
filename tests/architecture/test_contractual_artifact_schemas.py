from __future__ import annotations

import json
from pathlib import Path

from licitacion_2025_02.domain.contractual_artifacts import (
    AssignedWithdrawalContractV1,
    ContractPortionV1,
    DVCContractIntervalV1,
    PurchasePointContractEnergyV1,
)
from tools.schemas.generate_contractual_artifact_schemas import FILE_NAMES

ROOT = Path(__file__).resolve().parents[2]


def test_contractual_artifact_schemas_are_versioned_and_ordered() -> None:
    output_dir = ROOT / "config" / "schemas" / "artifacts" / "contractual"
    for model_type in (
        ContractPortionV1,
        AssignedWithdrawalContractV1,
        PurchasePointContractEnergyV1,
        DVCContractIntervalV1,
    ):
        path = output_dir / FILE_NAMES[model_type.schema_id]
        payload = json.loads(path.read_text(encoding="utf-8"))
        assert payload["title"] == model_type.schema_id
        assert payload["x-schema-version"] == "1.0.0"
        assert payload["x-csv-column-order"] == list(model_type.csv_fields())
