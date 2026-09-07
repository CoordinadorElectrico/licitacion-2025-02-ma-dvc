"""Regresión gobernada del baseline económico enero-junio de 2026."""

from __future__ import annotations

import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.domain.pricing import calculate_indexed_energy_price
from licitacion_2025_02.infrastructure.hashing import sha256_file

pytestmark = [pytest.mark.integration, pytest.mark.golden]
ROOT = Path(__file__).resolve().parents[2]
GOLDEN_DIR = ROOT / "tests" / "golden" / "2026S1"
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def _load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return payload


def test_approved_2026s1_prices_and_calendar_remain_reproducible() -> None:
    project = load_project_configuration(
        ROOT, contract_path=ROOT / "tests/golden/v0.5.0/contract.toml"
    )
    baseline = _load_json(GOLDEN_DIR / "expected_totals.json")
    tolerance = Decimal(baseline["tolerances"]["indexed_price_usd_mwh_abs"])

    assert tuple(baseline["periods"]) == (
        "202601",
        "202602",
        "202603",
        "202604",
        "202605",
        "202606",
    )
    for yyyymm, expected in baseline["periods"].items():
        period = f"{yyyymm[:4]}-{yyyymm[4:]}"
        price = calculate_indexed_energy_price(
            project.contract,
            project.cpi_observations(),
            period,
        ).price_energy_usd_mwh
        expected_price = Decimal(expected["indexed_energy_price_usd_mwh"])
        profile = project.expected_calendar_profile(period)

        assert abs(price - expected_price) <= tolerance
        assert profile["expected_operational_hours"] == expected["operational_hours"]
        assert (
            profile["expected_15min_intervals_per_zone"]
            == expected["operational_intervals"]["z2"]
            == expected["operational_intervals"]["z3"]
        )


def test_approved_2026s1_totals_are_internally_reconciled() -> None:
    baseline = _load_json(GOLDEN_DIR / "expected_totals.json")
    energy_tolerance = Decimal(baseline["tolerances"]["energy_mwh_abs"])
    dvc_tolerance = Decimal(baseline["tolerances"]["dvc_usd_abs"])

    energy_sums = {zone: Decimal("0") for zone in ("z2", "z3", "total")}
    dvc_sums = {zone: Decimal("0") for zone in ("z2", "z3", "total")}
    hours = 0
    for expected in baseline["periods"].values():
        hours += int(expected["operational_hours"])
        energy = {key: Decimal(value) for key, value in expected["equivalent_energy_mwh"].items()}
        dvc = {key: Decimal(value) for key, value in expected["dvc_usd"].items()}
        assert abs(energy["z2"] + energy["z3"] - energy["total"]) <= energy_tolerance
        assert abs(dvc["z2"] + dvc["z3"] - dvc["total"]) <= dvc_tolerance
        for zone in energy_sums:
            energy_sums[zone] += energy[zone]
            dvc_sums[zone] += dvc[zone]

    semester = baseline["semester_totals"]
    assert hours == semester["operational_hours"]
    for zone in energy_sums:
        assert (
            abs(energy_sums[zone] - Decimal(semester["equivalent_energy_mwh"][zone]))
            <= energy_tolerance
        )
        assert abs(dvc_sums[zone] - Decimal(semester["dvc_usd"][zone])) <= dvc_tolerance


def test_binary_reference_inputs_match_baseline_or_registered_drift() -> None:
    baseline = _load_json(GOLDEN_DIR / "expected_totals.json")
    drift = _load_json(GOLDEN_DIR / "reference_state_drift.json")
    registered = {entry["path"]: entry for entry in drift["files"]}
    binary_entries = {
        name: entry
        for name, entry in baseline["reference_inputs"].items()
        if Path(entry["path"]).suffix.lower() in {".xlsx", ".xlsm", ".xlsb"}
    }

    assert binary_entries
    for entry in binary_entries.values():
        path = ROOT / entry["path"]
        assert path.is_file()
        observed_sha256 = sha256_file(path)
        if entry["path"] == "templates/ma/MA_Licitacion2025_02_template.xlsx":
            approval = _load_json(ROOT / "tests/golden/v0.5.1/template_approval.json")
            assert approval["baseline_sha256"] == entry["sha256"]
            assert approval["current_sha256"] == observed_sha256
            continue
        registered_drift = registered.get(entry["path"])
        if registered_drift is None:
            assert observed_sha256 == entry["sha256"]
            continue

        assert registered_drift["baseline_sha256"] == entry["sha256"]
        assert observed_sha256 == registered_drift["current_sha256"]
        assert observed_sha256 != entry["sha256"]


def test_registered_reference_drift_is_explicit_and_stable() -> None:
    baseline = _load_json(GOLDEN_DIR / "expected_totals.json")
    drift = _load_json(GOLDEN_DIR / "reference_state_drift.json")

    assert drift["status"] == "REGISTERED_PREEXISTING_DRIFT"
    for entry in drift["files"]:
        path = ROOT / entry["path"]
        baseline_entries = baseline["reference_inputs"].values()
        matching = [item for item in baseline_entries if item["path"] == entry["path"]]
        assert len(matching) == 1
        assert matching[0]["sha256"] == entry["baseline_sha256"]
        assert SHA256_PATTERN.fullmatch(entry["baseline_sha256"])
        assert SHA256_PATTERN.fullmatch(entry["current_sha256"])
        assert path.is_file()
        assert sha256_file(path) == entry["current_sha256"]
        assert entry["current_sha256"] != entry["baseline_sha256"]

        if entry["classification"] == "line_endings_only_crlf_to_lf":
            lf_bytes = path.read_bytes()
            assert b"\r\n" not in lf_bytes
            crlf_bytes = lf_bytes.replace(b"\n", b"\r\n")
            assert hashlib.sha256(crlf_bytes).hexdigest() == entry["baseline_sha256"]
        else:
            assert entry["classification"] in {
                "content_drift_requires_governance_review",
                "content_drift_governed_operational_extension",
            }
            if entry["classification"] == "content_drift_governed_operational_extension":
                assert entry.get("reason")
                assert re.fullmatch(r"\d{6}", str(entry.get("introduced_for_period", "")))
