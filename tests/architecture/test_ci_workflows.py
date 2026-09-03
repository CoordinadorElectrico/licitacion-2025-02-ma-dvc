"""Invariantes estructurales de la integración continua del producto."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

pytestmark = pytest.mark.architecture
ROOT = Path(__file__).resolve().parents[2]
CI_WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
EXCEL_WORKFLOW = ROOT / ".github" / "workflows" / "excel-com.yml"
WINDOWS_PORTABLE_WORKFLOW = ROOT / ".github" / "workflows" / "windows-portable.yml"
SMOKE_BUDGET = ROOT / "config" / "performance" / "ci_smoke.toml"


def test_required_ci_gate_covers_quality_platforms_coverage_performance_and_build() -> None:
    workflow = CI_WORKFLOW.read_text(encoding="utf-8")

    required_fragments = (
        "ubuntu-24.04",
        "windows-2022",
        'python-version: "3.12"',
        "ruff check .",
        "ruff format --check .",
        "mypy",
        "python -m tools.docs.check_documentation",
        "-m tools.ci.run_coverage_gate",
        "--global-min 80",
        "--domain-min 90",
        "-m tools.ci.run_smoke_benchmarks",
        "-m tools.ci.smoke_install",
        "tools/schemas/generate_artifact_schemas.py --check",
        "tools/schemas/generate_run_schemas.py --check",
        "tools/schemas/generate_validation_schemas.py --check",
        "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1",
        "actions/setup-python@5fda3b95a4ea91299a34e894583c3862153e4b97 # v7.0.0",
        "astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0",
        "actions/upload-artifact@043fb46d1a93c77aae656e7c1c64a875d1fc6a0a # v7.0.1",
        "python -m tools.git.check_authorship audit-range",
        "--mode pr",
        "--mode release",
        "--base v0.4.0",
        "fetch-depth: 0",
        "name: CI · gate",
    )
    for fragment in required_fragments:
        assert fragment in workflow

    assert '-m "not performance and not excel_com"' in workflow
    assert (
        "needs: [authorship, quality, tests-core, coverage, performance-smoke, build-smoke]"
        in workflow
    )
    assert "AUTHORSHIP: ${{ needs.authorship.result }}" in workflow
    assert 'test "$AUTHORSHIP" = success' in workflow
    assert "shell: ${{ matrix.shell }}" not in workflow
    assert workflow.count("if: runner.os == 'Windows'") >= 5
    assert workflow.count("shell: cmd") >= 5
    assert workflow.count("if: runner.os == 'Linux'") >= 5
    assert workflow.count("shell: bash") >= 5

    # Las acciones externas quedan fijadas a SHA completo: evita tags inexistentes
    # o mutables y hace reproducible el bootstrap de la CI.
    assert "@v7" not in workflow
    assert "@v9" not in workflow


def test_excel_com_is_manual_and_requires_dedicated_windows_runner() -> None:
    workflow = EXCEL_WORKFLOW.read_text(encoding="utf-8")

    assert "workflow_dispatch:" in workflow
    assert "pull_request:" not in workflow
    assert "push:" not in workflow
    assert "[self-hosted, Windows, X64, excel]" in workflow
    assert 'RUN_EXCEL_COM_TESTS: "1"' in workflow
    assert "shell: cmd" in workflow
    assert "--extra excel-com" in workflow
    assert "pytest -q -m excel_com" in workflow
    assert "actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1" in workflow
    assert "actions/setup-python@5fda3b95a4ea91299a34e894583c3862153e4b97 # v7.0.0" in workflow
    assert "astral-sh/setup-uv@c771a70e6277c0a99b617c7a806ffedaca235ff9 # v9.0.0" in workflow
    assert "@v7" not in workflow
    assert "@v9" not in workflow


def test_ci_performance_budget_is_explicitly_non_authoritative() -> None:
    with SMOKE_BUDGET.open("rb") as file:
        budget = tomllib.load(file)

    assert budget["authoritative"] is False
    assert budget["runner_comparability_required"] is False
    assert budget["formal_comparison_phase"] == 12
    assert budget["purpose"] == "order_of_magnitude_regression_detection"
    benchmarks = budget["benchmarks"]
    assert len(benchmarks) == 3
    assert all(int(item["rows"]) > 0 for item in benchmarks)
    assert all(float(item["minimum"]) > 0 for item in benchmarks)


def test_windows_portable_workflow_builds_verifies_and_smokes_without_powershell() -> None:
    workflow = WINDOWS_PORTABLE_WORKFLOW.read_text(encoding="utf-8")

    required_fragments = (
        "windows-2022",
        "shell: cmd",
        "uv sync --locked --extra dev",
        "flet --version",
        "python -m tools.build.windows_portable",
        "python -m tools.build.verify_portable",
        "python -m tools.build.portable_smoke",
        "--require-antivirus",
        "WINDOWS_SIGNING_PFX_BASE64",
        "WINDOWS_SIGNING_PFX_PASSWORD",
        "actions/upload-artifact@043fb46d1a93c77aae656e7c1c64a875d1fc6a0a",
        "_dist/windows-portable",
    )
    for fragment in required_fragments:
        assert fragment in workflow

    assert "powershell" not in workflow.casefold()
    assert "fetch-depth: 0" in workflow
    assert "push:" in workflow
    assert "branches: [dev]" in workflow
    assert 'tags: ["v*"]' in workflow
    assert "startsWith(github.ref, 'refs/tags/v')" in workflow
    assert "release_candidate" in workflow
    assert "github.base_ref == 'main'" in workflow
    assert "startsWith(github.head_ref, 'release/')" in workflow
    assert "--require-signing" not in workflow
    assert workflow.count("--require-antivirus") >= 2
    assert "if-no-files-found: error" in workflow
