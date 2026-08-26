"""Regresión estructural del baseline auténtico de la release v0.4.0."""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any, cast

import pytest

from licitacion_2025_02.infrastructure.hashing import sha256_file
from tools.baseline.capture_released_v040 import PERIODS, ReleasedBaselineSelection

pytestmark = [pytest.mark.integration, pytest.mark.golden, pytest.mark.run]
ROOT = Path(__file__).resolve().parents[2]
GOLDEN_DIR = ROOT / "tests" / "golden" / "2026S1"
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
RELEASE_COMMIT = "b8f9be75a58f9c6007941e202f001e7f74820c0e"


def _load(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert isinstance(payload, dict)
    return cast(dict[str, Any], payload)


def _assert_hash(value: object) -> None:
    assert SHA256_PATTERN.fullmatch(str(value))


def test_released_v040_baseline_has_exact_release_identity() -> None:
    selection_path = GOLDEN_DIR / "released_v0.4.0.selection.json"
    selection = ReleasedBaselineSelection.model_validate_json(selection_path.read_bytes())
    baseline = _load(GOLDEN_DIR / "released_v0.4.0.json")

    assert baseline["baseline_id"] == selection.baseline_id
    assert baseline["source"]["release_tag"] == "v0.4.0"
    assert baseline["source"]["release_commit"] == RELEASE_COMMIT
    assert baseline["source"]["application_version"] == "0.4.0"
    assert baseline["source"]["selection_sha256"] == sha256_file(selection_path)
    assert tuple(baseline["periods"]) == PERIODS
    assert {period: item["run_id"] for period, item in baseline["periods"].items()} == {
        period: selected.run_id for period, selected in selection.periods.items()
    }


def test_released_v040_runs_publications_and_packages_are_frozen() -> None:
    baseline = _load(GOLDEN_DIR / "released_v0.4.0.json")

    for period, item in baseline["periods"].items():
        run = item["run"]
        validation = item["validation"]
        publication = item["publication"]
        package = item["package"]

        assert item["run_id"].startswith(f"{period}-")
        assert run["status"] == "VALIDATED"
        assert run["sealed"] is True
        assert run["complete"] is True
        assert run["publishable"] is True
        assert run["application_version"] == "0.4.0"
        assert run["git_commit"] == RELEASE_COMMIT
        assert run["verified_files"] > 0
        assert run["verified_bytes"] > 0
        for field in (
            "run_manifest_sha256",
            "configuration_set_sha256",
            "effective_configuration_set_sha256",
            "source_set_sha256",
            "template_sha256",
            "input_set_sha256",
            "output_set_sha256",
        ):
            _assert_hash(run[field])

        assert validation["status"] == "PASS"
        assert validation["publishable"] is True
        assert validation["postseal_verification_status"] == "PASS"
        assert validation["sealed_validation_errors"] == []
        assert validation["formal_report_publishable"] is False
        assert validation["formal_report_postseal_verification_status"] == "PENDING"
        assert validation["performance_gate_status"] == "PASS"
        for field in (
            "policy_sha256",
            "artifact_set_sha256",
            "validation_report_sha256",
        ):
            _assert_hash(validation[field])

        assert publication["status"] == "PUBLISHED"
        assert publication["verified_files"] > 0
        assert publication["verified_bytes"] > 0
        _assert_hash(publication["publication_manifest_sha256"])
        assert publication["output_set_sha256"] == run["output_set_sha256"]

        assert package["path"].startswith(f"packages/official/licitacion_2025_02/{period}/")
        assert package["path"].endswith(".zip")
        assert package["sidecar_path"] == f"{package['path']}.sha256"
        assert package["verified_files"] > 0
        assert package["verified_bytes"] > 0
        assert package["uncompressed_bytes"] > 0
        for field in (
            "archive_sha256",
            "sidecar_sha256",
            "package_manifest_sha256",
            "package_content_set_sha256",
        ):
            _assert_hash(package[field])


def test_released_v040_artifacts_preserve_interval_structure() -> None:
    baseline = _load(GOLDEN_DIR / "released_v0.4.0.json")

    for item in baseline["periods"].values():
        economics = item["economics"]
        artifacts = item["artifacts"]
        expected_intervals = economics["operational_intervals"]

        assert artifacts["ma_z2"]["schema_id"] == "ma_interval@2.0.0"
        assert artifacts["ma_z3"]["schema_id"] == "ma_interval@2.0.0"
        assert artifacts["dvc_15min"]["schema_id"] == "dvc_interval@2.0.0"
        assert artifacts["dvc_hourly"]["schema_id"] == "dvc_hour@2.0.0"
        assert artifacts["ma_z2"]["unique_intervals_by_zone"] == {"Z2": expected_intervals["z2"]}
        assert artifacts["ma_z3"]["unique_intervals_by_zone"] == {"Z3": expected_intervals["z3"]}
        assert artifacts["dvc_15min"]["unique_intervals_by_zone"] == {
            "Z2": expected_intervals["z2"],
            "Z3": expected_intervals["z3"],
        }
        assert artifacts["dvc_hourly"]["row_count"] == economics["operational_hours"]
        for artifact in artifacts.values():
            _assert_hash(artifact["sha256"])
            if "canonical_sha256" in artifact:
                _assert_hash(artifact["canonical_sha256"])
                assert artifact["row_count"] > 0
                assert artifact["size_bytes"] > 0
                assert artifact["fields"]


def test_released_v040_economics_reconcile_with_historical_golden() -> None:
    baseline = _load(GOLDEN_DIR / "released_v0.4.0.json")
    historical = _load(GOLDEN_DIR / "expected_totals.json")
    energy_tolerance = Decimal(str(baseline["tolerances"]["energy_mwh_abs"]))
    dvc_tolerance = Decimal(str(baseline["tolerances"]["dvc_usd_abs"]))
    price_tolerance = Decimal(str(baseline["tolerances"]["indexed_price_usd_mwh_abs"]))

    for period in PERIODS:
        observed = baseline["periods"][period]["economics"]
        expected = historical["periods"][period]
        assert observed["operational_hours"] == expected["operational_hours"]
        assert observed["operational_intervals"] == expected["operational_intervals"]
        assert (
            abs(
                Decimal(observed["indexed_energy_price_usd_mwh"])
                - Decimal(expected["indexed_energy_price_usd_mwh"])
            )
            <= price_tolerance
        )
        for group, tolerance in (
            ("equivalent_energy_mwh", energy_tolerance),
            ("dvc_usd", dvc_tolerance),
        ):
            for zone in ("z2", "z3", "total"):
                assert (
                    abs(Decimal(observed[group][zone]) - Decimal(expected[group][zone]))
                    <= tolerance
                )

    observed_semester = baseline["semester_totals"]
    expected_semester = historical["semester_totals"]
    assert observed_semester["operational_hours"] == expected_semester["operational_hours"]
    for group, tolerance in (
        ("equivalent_energy_mwh", energy_tolerance),
        ("dvc_usd", dvc_tolerance),
    ):
        for zone in ("z2", "z3", "total"):
            assert (
                abs(
                    Decimal(observed_semester[group][zone])
                    - Decimal(expected_semester[group][zone])
                )
                <= tolerance
            )


def test_reference_drift_is_closed_for_software_regression_without_false_claims() -> None:
    baseline = _load(GOLDEN_DIR / "released_v0.4.0.json")
    resolution_path = GOLDEN_DIR / "reference_state_resolution_v0.4.0.json"
    resolution = _load(resolution_path)

    assert resolution["status"] == "CLOSED_FOR_V0.4.0_SOFTWARE_REGRESSION"
    assert resolution["institutional_provenance_status"] == "OUTSIDE_GIT_NOT_ASSERTED"
    assert baseline["source"]["reference_resolution_sha256"] == sha256_file(resolution_path)
    for entry in resolution["files"]:
        path = ROOT / entry["path"]
        assert path.is_file()
        assert sha256_file(path) == entry["released_v0.4.0_sha256"]
        captured = baseline["reference_inputs"][entry["path"]]
        assert captured["repository_sha256"] == entry["released_v0.4.0_sha256"]
        assert captured["all_released_runs_match_repository"] is True
        assert tuple(captured["released_run_sha256"]) == PERIODS
        assert set(captured["released_run_sha256"].values()) == {entry["released_v0.4.0_sha256"]}


def test_released_baseline_contains_no_local_absolute_paths() -> None:
    text = (GOLDEN_DIR / "released_v0.4.0.json").read_text(encoding="utf-8")

    assert "C:\\" not in text
    assert "C:/" not in text
    assert "/Users/" not in text
    assert "/home/" not in text
    assert "AppData" not in text
