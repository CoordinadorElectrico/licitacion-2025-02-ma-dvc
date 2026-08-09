"""Pruebas del protocolo formal de rendimiento."""

from __future__ import annotations

import csv
import json
from decimal import Decimal
from pathlib import Path

import pytest

from tools.performance.dvc_parity import compare_dvc, discover_dvc
from tools.performance.formal_report import (
    evaluate,
    load_specification,
    render_markdown,
)
from tools.performance.manifest import build_manifest, compare_manifests
from tools.performance.measure_process import measure_process

pytestmark = pytest.mark.unit


def _write_measurement(
    directory: Path,
    *,
    version: str,
    scenario: str,
    state: str,
    iteration: int,
    seconds: float,
) -> None:
    payload = {
        "schema_version": 1,
        "version": version,
        "scenario": scenario,
        "cache_state": state,
        "iteration": iteration,
        "return_code": 0,
        "wall_seconds": seconds,
        "environment_fingerprint_sha256": "machine-a",
        "input_manifest_sha256": "inputs-a",
    }
    (directory / f"{scenario}-{state}-{iteration}.json").write_text(
        json.dumps(payload),
        encoding="utf-8",
    )


def test_manifest_is_stable_and_hashes_files(tmp_path: Path) -> None:
    (tmp_path / "b.txt").write_text("b", encoding="utf-8")
    (tmp_path / "a.txt").write_text("a", encoding="utf-8")

    manifest = build_manifest(tmp_path)

    assert manifest["file_count"] == 2
    files = manifest["files"]
    assert isinstance(files, list)
    assert [item["path"] for item in files if isinstance(item, dict)] == [
        "a.txt",
        "b.txt",
    ]
    assert isinstance(manifest["content_digest_sha256"], str)


def test_manifest_comparison_ignores_root_and_creation_time(tmp_path: Path) -> None:
    left_root = tmp_path / "left"
    right_root = tmp_path / "right"
    left_root.mkdir()
    right_root.mkdir()
    (left_root / "input.csv").write_text("a;b\n1;2\n", encoding="utf-8")
    (right_root / "input.csv").write_text("a;b\n1;2\n", encoding="utf-8")
    left_path = tmp_path / "left.json"
    right_path = tmp_path / "right.json"
    left_path.write_text(json.dumps(build_manifest(left_root)), encoding="utf-8")
    right_path.write_text(json.dumps(build_manifest(right_root)), encoding="utf-8")

    report = compare_manifests(left_path, right_path)

    assert report["status"] == "PASS"
    assert report["same_files"] is True


def test_measure_process_records_success_and_throughput(tmp_path: Path) -> None:
    output = tmp_path / "measurement.json"
    environment = tmp_path / "environment.json"
    environment.write_text(
        json.dumps({"machine": {"fingerprint_sha256": "machine-a"}}),
        encoding="utf-8",
    )
    input_manifest = tmp_path / "inputs.json"
    input_manifest.write_text(
        json.dumps({"content_digest_sha256": "inputs-a"}),
        encoding="utf-8",
    )

    report = measure_process(
        version="v0.4.0",
        scenario="generic_contract",
        cache_state="warm",
        iteration=1,
        cwd=tmp_path,
        output=output,
        command=[
            "python",
            "-c",
            "from pathlib import Path; Path('ok.txt').write_text('ok')",
        ],
        row_count=100,
        environment_file=environment,
        input_manifest=input_manifest,
    )

    assert report["return_code"] == 0
    assert report["scenario"] == "generic_contract"
    assert report["environment_fingerprint_sha256"] == "machine-a"
    assert isinstance(report["input_manifest_sha256"], str)
    assert isinstance(report["rows_per_second"], float)
    assert output.is_file()


def test_dvc_parity_is_exact_and_decimal_safe(tmp_path: Path) -> None:
    baseline = tmp_path / "baseline"
    candidate = tmp_path / "candidate"
    baseline.mkdir()
    candidate.mkdir()

    for root in (baseline, candidate):
        with (root / "resumen_dvc.csv").open(
            "w",
            encoding="utf-8",
            newline="",
        ) as stream:
            writer = csv.writer(stream, delimiter=";")
            writer.writerow(["zona", "DVC_USD"])
            writer.writerow(["Z1", "1.234,50"])
            writer.writerow(["Z2", "-34,50"])

    baseline_candidates = discover_dvc(baseline)
    assert len(baseline_candidates) == 1
    assert baseline_candidates[0].total == Decimal("1200.00")

    report = compare_dvc(
        baseline_root=baseline,
        candidate_root=candidate,
        baseline_selector=None,
        candidate_selector=None,
        absolute_tolerance=Decimal("0"),
        relative_tolerance=Decimal("0"),
        period=None,
    )

    assert report["status"] == "PASS"
    assert report["difference_usd"] == "0.00"


def test_dvc_discovery_can_filter_period(tmp_path: Path) -> None:
    for period, total in (("202605", "10"), ("202606", "20")):
        directory = tmp_path / period
        directory.mkdir()
        (directory / f"dvc_resumen__{period}.json").write_text(
            json.dumps({"dvc_total_usd": total}),
            encoding="utf-8",
        )

    candidates = discover_dvc(tmp_path, period="2026-06")

    assert len(candidates) == 1
    assert candidates[0].total == Decimal("20")


def test_formal_report_enforces_all_ratios_and_dvc(tmp_path: Path) -> None:
    spec_path = Path("benchmarks/formal/v031_v04_202606.toml")
    specification = load_specification(spec_path)
    measurements = tmp_path / "measurements"
    measurements.mkdir()

    scenario_seconds = {
        "v031_total": 10.0,
        "v04_core": 9.0,
        "v04_immutable_total": 10.0,
        "v031_assigned_withdrawals": 2.0,
        "v04_assigned_withdrawals": 2.0,
        "v031_purchase_point_energy": 3.0,
        "v04_purchase_point_energy": 2.5,
        "v031_dvc": 4.0,
        "v04_dvc": 3.5,
    }
    scenario_versions = {
        name: ("v0.3.1" if name.startswith("v031") else "v0.4.0") for name in scenario_seconds
    }

    for scenario in specification.scenarios:
        for state in scenario.required_states:
            for iteration in range(1, scenario.runs_per_state + 1):
                _write_measurement(
                    measurements,
                    version=scenario_versions[scenario.name],
                    scenario=scenario.name,
                    state=state,
                    iteration=iteration,
                    seconds=scenario_seconds[scenario.name],
                )

    dvc_path = tmp_path / "dvc.json"
    dvc_path.write_text(
        json.dumps({"status": "PASS"}),
        encoding="utf-8",
    )

    report = evaluate(
        spec=specification,
        measurements_dir=measurements,
        dvc_parity_paths=(dvc_path,),
    )

    assert report["status"] == "PASS"
    assert report["dvc_parity_policy"] == "tests/golden/2026S1/expected_totals.json"
    assert "tolerancia gobernada" in render_markdown(report)


def test_specification_rejects_fewer_than_three_runs(tmp_path: Path) -> None:
    source = Path("benchmarks/formal/v031_v04_202606.toml").read_text(encoding="utf-8")
    invalid = tmp_path / "invalid.toml"
    invalid.write_text(source.replace("cold_runs = 3", "cold_runs = 2"), encoding="utf-8")

    with pytest.raises(ValueError, match="exactamente 3 cold"):
        load_specification(invalid)
