"""El publish gate debe depender de validación sellada real."""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.architecture
ROOT = Path(__file__).resolve().parents[2]


def test_publication_invokes_sealed_run_validation() -> None:
    source = (ROOT / "src" / "licitacion_2025_02" / "application" / "publication.py").read_text(
        encoding="utf-8"
    )
    assert "validate_sealed_run" in source
    assert "if not validation.passed" in source


def test_run_service_defers_controls_until_performance_is_known() -> None:
    source = (ROOT / "src" / "licitacion_2025_02" / "application" / "run_service.py").read_text(
        encoding="utf-8"
    )
    assert "defer_controls=True" in source
    assert "run_formal_validation" in source
    assert source.index("performance_gate = evaluate_performance_budget") < source.index(
        "formal_report = None"
    )


def test_new_lifecycle_separates_economic_performance_and_eligibility() -> None:
    lifecycle = (
        ROOT / "src" / "licitacion_2025_02" / "application" / "lifecycle_service.py"
    ).read_text(encoding="utf-8")
    finalization = (
        ROOT / "src" / "licitacion_2025_02" / "application" / "finalization.py"
    ).read_text(encoding="utf-8")

    assert "def economic_validation(" in lifecycle
    assert "def assess_performance(" in lifecycle
    assert "def decide_publication_eligibility(" in lifecycle
    assert "evaluate_performance_budget(manifest.metrics" in lifecycle
    assert "ImmutableRunService" not in lifecycle
    assert "build_official_package" in finalization
    assert "reuse_existing=True" in finalization
