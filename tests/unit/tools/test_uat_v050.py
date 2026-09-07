"""Pruebas del orquestador de evidencia UAT v0.5.0."""

from __future__ import annotations

import json
import struct
import zlib
from pathlib import Path

import pytest

from tools.uat.v050 import build_uat_bundle, manual_acceptance_template, release_readiness


@pytest.mark.unit
def test_release_readiness_requires_version_docs_and_screenshot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "README.md").write_text("v0.5.0\n", encoding="utf-8")
    (tmp_path / "CHANGELOG.md").write_text("[0.5.0]\n", encoding="utf-8")
    (tmp_path / ".github").mkdir()
    (tmp_path / ".github/RELEASE_NOTES_v0.5.0.md").write_text("v0.5.0\n", encoding="utf-8")
    (tmp_path / "docs/assets").mkdir(parents=True)
    (tmp_path / "docs/assets/gui-dashboard-v0.5.0.png").write_bytes(_png(1600, 900))
    (tmp_path / "docs/assets/UAT-v0.5.0-sanitizado.json").write_text(
        json.dumps({"status": "PASS", "release_version": "0.5.0"}),
        encoding="utf-8",
    )
    (tmp_path / "config").mkdir()
    (tmp_path / "config/calculation_methodology.json").write_text(
        json.dumps({"methodology": {"version_target": "v0.5.0"}}),
        encoding="utf-8",
    )
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname="licitacion-2025-02-ma-dvc"\nversion="0.5.0"\n',
        encoding="utf-8",
    )
    (tmp_path / "uv.lock").write_text(
        'version = 1\n[[package]]\nname = "licitacion-2025-02-ma-dvc"\nversion = "0.5.0"\n',
        encoding="utf-8",
    )
    config = tmp_path / "uat.toml"
    config.write_text('release_version="0.5.0"\n', encoding="utf-8")

    values = {
        ("branch", "--show-current"): "release/v0.5.0",
        ("status", "--porcelain=v1", "--untracked-files=all"): "",
        ("rev-parse", "HEAD"): "abc",
    }
    monkeypatch.setattr("tools.uat.v050._git", lambda _root, *args: values[tuple(args)])
    monkeypatch.setattr("tools.uat.v050.__version__", "0.5.0")

    report = release_readiness(tmp_path, config)
    assert report["status"] == "PASS"
    assert all(report["checks"].values())


def _png(width: int, height: int) -> bytes:
    signature = b"\x89PNG\r\n\x1a\n"
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    ihdr = struct.pack(">I", len(ihdr_data)) + b"IHDR" + ihdr_data
    ihdr += struct.pack(">I", zlib.crc32(b"IHDR" + ihdr_data) & 0xFFFFFFFF)
    iend = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", zlib.crc32(b"IEND") & 0xFFFFFFFF)
    return signature + ihdr + iend


@pytest.mark.unit
def test_uat_bundle_sanitizes_and_requires_all_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # El fixture certifica el bundle histórico v0.5.0, no una metodología nueva.
    monkeypatch.setattr("tools.uat.v050.__version__", "0.5.0")
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    config = tmp_path / "uat.toml"
    config.write_text(
        """release_version = "0.5.0"
candidate_version = "0.5.0rc1"
[release]
require_signed_windows = false
require_antivirus = true
[evidence]
inventory = "inventory.json"
catalog = "catalog.json"
comparison = "comparison.json"
portable_verify = "verify.json"
portable_smoke = "smoke.json"
manual_acceptance = "manual.json"
screenshot = "dashboard.png"
""",
        encoding="utf-8",
    )

    payloads = {
        "inventory.json": {
            "status": "PASS",
            "period": "202607",
            "ready": True,
            "missing": [],
            "root": "C:/private/root",
            "items": [
                {
                    "key": "cmg_15min",
                    "destination": "data/raw/202607/cmg/input.csv",
                    "path": "C:/private/root/data/raw/202607/cmg/input.csv",
                    "exists": True,
                    "size_bytes": 10,
                    "sha256": "a" * 64,
                }
            ],
        },
        "catalog.json": {
            "status": "PASS",
            "start_period": "202601",
            "end_period": "202607",
            "missing_periods": [],
            "entries": [
                {
                    "period": "202607",
                    "run_id": "run-1",
                    "status": "COMPLETED",
                    "dvc_total_usd": "10.00",
                    "aliases": ["current"],
                    "published": True,
                    "package_status": "VERIFIED",
                    "artifacts": {"run_dir": "C:/private/run"},
                }
            ],
        },
        "comparison.json": {
            "status": "PASS",
            "period": "202607",
            "first": {"run_id": "run-1"},
            "second": {"run_id": "run-2"},
            "dvc_delta_usd": "0.00",
            "tolerance_usd": "0.01",
            "distinct_run_ids": True,
            "distinct_manifests": True,
            "first_manifest_sha256": "b" * 64,
            "second_manifest_sha256": "c" * 64,
        },
        "verify.json": {
            "status": "PASS",
            "version": "0.5.0",
            "archive_sha256": "d" * 64,
            "external_checksum_verified": True,
            "signed": False,
            "antivirus": "PASS",
            "files": 10,
            "checksums_verified": 9,
        },
        "smoke.json": {
            "status": "PASS",
            "archive_sha256": "d" * 64,
            "path_with_spaces_and_accents": True,
            "external_python_required": False,
            "external_uv_required": False,
            "external_git_required": False,
            "powershell_required": False,
            "administrator_required": False,
            "health_check": {"status": "PASS"},
        },
    }
    for name, payload in payloads.items():
        (evidence / name).write_text(json.dumps(payload), encoding="utf-8")

    manual = manual_acceptance_template()
    manual["status"] = "PASS"
    manual["checks"] = {key: True for key in manual["checks"]}
    (evidence / "manual.json").write_text(json.dumps(manual), encoding="utf-8")
    (evidence / "dashboard.png").write_bytes(_png(1600, 900))

    report = build_uat_bundle(tmp_path, config, evidence)

    assert report["status"] == "PASS"
    serialized = json.dumps(report)
    assert "C:/private/root" not in serialized
    assert "C:/private/run" not in serialized


@pytest.mark.unit
def test_uat_bundle_can_require_signature_when_policy_demands_it(tmp_path: Path) -> None:
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    config = tmp_path / "uat.toml"
    config_text = (
        'release_version = "0.5.0"\n'
        'candidate_version = "0.5.0rc1"\n'
        "[release]\n"
        "require_signed_windows = true\n"
        "require_antivirus = true\n"
        "[evidence]\n"
        'inventory = "inventory.json"\n'
        'catalog = "catalog.json"\n'
        'comparison = "comparison.json"\n'
        'portable_verify = "verify.json"\n'
        'portable_smoke = "smoke.json"\n'
        'manual_acceptance = "manual.json"\n'
        'screenshot = "dashboard.png"\n'
    )
    config.write_text(config_text, encoding="utf-8")

    payloads = {
        "inventory.json": {"status": "PASS", "ready": True, "missing": [], "items": []},
        "catalog.json": {"status": "PASS", "missing_periods": [], "entries": []},
        "comparison.json": {"status": "PASS"},
        "verify.json": {
            "status": "PASS",
            "external_checksum_verified": True,
            "signed": False,
            "antivirus": "PASS",
        },
        "smoke.json": {"status": "PASS"},
    }
    for name, payload in payloads.items():
        (evidence / name).write_text(json.dumps(payload), encoding="utf-8")

    manual = manual_acceptance_template()
    manual["checks"] = {key: True for key in manual["checks"]}
    (evidence / "manual.json").write_text(json.dumps(manual), encoding="utf-8")
    (evidence / "dashboard.png").write_bytes(_png(1600, 900))

    report = build_uat_bundle(tmp_path, config, evidence)
    assert report["status"] == "FAIL"
    assert report["checks"]["portable_verify"] is False
