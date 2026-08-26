from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUDGET = ROOT / "config" / "performance" / "contractual_cne_v1.toml"


def test_contractual_cne_budget_is_frozen_from_preimplementation_evidence() -> None:
    payload = tomllib.loads(BUDGET.read_text(encoding="utf-8"))
    assert payload["baseline_period"] == "202606"
    baseline = payload["baseline"]
    assert baseline["assigned_rows"] == 2_928_960
    assert baseline["purchase_rows_z2"] == 28_800
    assert baseline["purchase_rows_z3"] == 46_080
    assert baseline["purchase_seconds_z2"] == 20.23573660000693
    assert baseline["purchase_seconds_z3"] == 31.702256699994905
    assert baseline["workflow_seconds"] == 277.20638899999904


def test_contractual_cne_budget_is_bounded_and_not_posthoc() -> None:
    payload = tomllib.loads(BUDGET.read_text(encoding="utf-8"))
    limits = payload["limits"]
    assert 1 < limits["max_assigned_contract_expansion_factor"] <= 4
    assert 1 < limits["max_purchase_contract_expansion_factor_vs_legacy_logical_routes"] <= 4
    assert limits["max_purchase_contract_total_seconds"] <= 600
    assert limits["max_dvc_contract_total_seconds"] <= 600
    assert limits["max_workflow_seconds"] <= 1800
    assert limits["max_peak_memory_mib"] <= 2048
    assert limits["min_purchase_contract_input_rows_per_second"] >= 3000
