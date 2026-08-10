"""Coherencia de licitación, contrato y capacidades del runtime."""

from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.application.configuration_consistency import (
    runtime_compatibility_check,
    tender_contract_checks,
)
from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.domain.validation import ValidationStatus
from licitacion_2025_02.infrastructure.project_config import load_tender_specification

ROOT = Path(__file__).resolve().parents[2]


def test_productive_2025_02_matches_contract_and_runtime() -> None:
    project = load_project_configuration(ROOT)
    checks = tender_contract_checks(project.tender, project.contract)
    assert all(check.status == ValidationStatus.PASS for check in checks)
    runtime = runtime_compatibility_check(project.tender, project.validation.runtime)
    assert runtime.status == ValidationStatus.PASS


def test_draft_2026_01_is_not_supported_by_current_runtime() -> None:
    project = load_project_configuration(ROOT)
    tender = load_tender_specification(
        ROOT / "config" / "tenders" / "examples" / "licitacion_2026_01.example.toml"
    )
    check = runtime_compatibility_check(tender, project.validation.runtime)
    assert check.status == ValidationStatus.FAIL
    assert check.observed["zones"] == ["Z1", "Z2", "Z3", "Z4"]
