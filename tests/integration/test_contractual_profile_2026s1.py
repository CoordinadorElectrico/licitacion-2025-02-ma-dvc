"""Regresión estructural del perfil CNE de Asignación DX 2026S1."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "tests/golden/2026S1/contractual_profile_v1.json"


def test_contractual_profile_2026s1_is_complete_and_classified() -> None:
    payload = json.loads(PROFILE.read_text(encoding="utf-8"))

    assert payload["status"] == "PASS"
    assert payload["selection"]["periods"] == [
        "202601",
        "202602",
        "202603",
        "202604",
        "202605",
        "202606",
    ]
    assert payload["catalog"]["entries"] == 48
    assert payload["catalog"]["direct_entries"] == 21
    assert payload["catalog"]["dx_entries"] == 27
    assert payload["catalog"]["blocks"] == ["A", "B", "C"]
    assert payload["blocking_issues"] == []
    assert payload["cross_period"]["target_groups_never_observed"] == []
    assert payload["cross_period"]["contract_codes_exact"]
    assert payload["cross_period"]["supplier_aliases"]["ENEL_GENERACION"]

    for period in payload["selection"]["periods"]:
        item = payload["periods"][period]
        assert item["source_sha256"]
        assert item["target_rows"] > 0
        assert item["target_rows_without_group"] == 0
        assert item["contract_code_with_unexpected_supplier_rows"] == 0
        assert item["unmatched_target_groups"] == []
