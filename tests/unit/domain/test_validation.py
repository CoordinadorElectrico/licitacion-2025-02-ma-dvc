"""Pruebas de contratos formales de validación."""

from __future__ import annotations

from decimal import Decimal

import pytest

from licitacion_2025_02.domain.validation import (
    RuntimeCompatibilityConfig,
    ValidationCategory,
    ValidationCheck,
    ValidationDecision,
    ValidationPolicy,
    ValidationScanConfig,
    ValidationStatus,
    ValidationTolerances,
    WarningPolicy,
    derive_validation_status,
    summarize_checks,
)


def _policy(warning_policy: WarningPolicy = WarningPolicy.ALLOW) -> ValidationPolicy:
    return ValidationPolicy(
        schema_version="1.0.0",
        policy_id="test_policy",
        warning_policy=warning_policy,
        official_acceptance_requires_pass=True,
        require_clean_run=True,
        require_performance_gate=True,
        require_postseal_verification=True,
        tolerances=ValidationTolerances(
            decimal_abs=Decimal("1e-9"),
            price_usd_mwh_abs=Decimal("1e-9"),
            factor_sum_abs=Decimal("1e-6"),
            energy_kwh_abs=Decimal("0.001"),
            energy_mwh_abs=Decimal("0.000001"),
            dvc_usd_abs=Decimal("0.01"),
        ),
        scan=ValidationScanConfig(
            sample_first_rows=32,
            sample_every_rows=250000,
            max_examples=20,
            encoding="utf-8-sig",
            delimiter=";",
            batch_rows=8192,
            io_buffer_bytes=8388608,
            min_rows_per_second=10000,
        ),
        runtime=RuntimeCompatibilityConfig(supported_zone_ids=("Z2", "Z3")),
    )


def _check(status: ValidationStatus) -> ValidationCheck:
    return ValidationCheck(
        check_id=f"test.{status.value.lower()}",
        category=ValidationCategory.INPUTS,
        status=status,
        title="Control",
        message="Resultado",
    )


def test_status_precedence_and_summary() -> None:
    checks = [_check(ValidationStatus.PASS), _check(ValidationStatus.WARNING)]
    assert derive_validation_status(checks) == ValidationStatus.WARNING
    summary = summarize_checks(checks)
    assert (summary.total, summary.passed, summary.warnings, summary.failed) == (2, 1, 1, 0)
    assert (
        derive_validation_status([*checks, _check(ValidationStatus.FAIL)]) == ValidationStatus.FAIL
    )


def test_warning_policy_and_official_acceptance() -> None:
    allow = _policy()
    reject = _policy(WarningPolicy.REJECT)
    assert allow.accepts(ValidationStatus.WARNING)
    assert not allow.accepts(ValidationStatus.WARNING, official=True)
    assert not reject.accepts(ValidationStatus.WARNING)
    assert allow.accepts(ValidationStatus.PASS, official=True)


def test_validation_decision_requires_every_gate() -> None:
    decision = ValidationDecision(
        preseal_eligible=True,
        formal_status_accepted=True,
        performance_gate_passed=True,
        clean_run=True,
        postseal_verification_status="PASS",
        publishable=True,
    )
    assert decision.publishable
    with pytest.raises(ValueError, match="publishable"):
        ValidationDecision(
            preseal_eligible=True,
            formal_status_accepted=True,
            performance_gate_passed=True,
            clean_run=True,
            postseal_verification_status="PENDING",
            publishable=True,
        )


def test_evidence_paths_must_be_portable() -> None:
    with pytest.raises(ValueError, match="portable"):
        ValidationCheck(
            check_id="test.path",
            category=ValidationCategory.INPUTS,
            status=ValidationStatus.PASS,
            title="Path",
            message="Bad",
            source_files=("C:/absolute/file.csv",),
        )
