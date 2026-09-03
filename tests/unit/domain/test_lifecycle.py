"""Contratos unitarios del lifecycle desacoplado."""

from __future__ import annotations

from licitacion_2025_02.domain.lifecycle import (
    EconomicValidationRecord,
    EconomicValidationStatus,
    LifecycleRecordReference,
    PerformanceAssessmentCheck,
    PerformanceAssessmentRecord,
    PerformanceAssessmentStatus,
    PublicationEligibilityDecision,
    PublicationEligibilityStatus,
    RunManifestV2,
)
from licitacion_2025_02.domain.runs import RunStatus

_DIGEST = "a" * 64


def test_economic_pass_is_independent_from_performance() -> None:
    record = EconomicValidationRecord(
        record_id="economic-1",
        contract_id="licitacion_2025_02",
        period="202606",
        run_id="run-1",
        generated_at_utc="2026-08-28T12:00:00+00:00",
        operator="alvaro",
        run_manifest_sha256=_DIGEST,
        output_set_sha256=_DIGEST,
        verification_status="PASS",
        formal_report_id="formal-1",
        formal_report_sha256=_DIGEST,
        formal_status="PASS",
        status=EconomicValidationStatus.PASS,
        input_fingerprint_sha256=_DIGEST,
    )

    assert record.status is EconomicValidationStatus.PASS
    assert "performance" not in EconomicValidationRecord.model_fields


def test_performance_fail_is_a_valid_separate_record() -> None:
    record = PerformanceAssessmentRecord(
        assessment_id="performance-1",
        contract_id="licitacion_2025_02",
        period="202606",
        run_id="run-1",
        generated_at_utc="2026-08-28T12:01:00+00:00",
        operator="alvaro",
        reason="manual_reevaluation",
        run_manifest_sha256=_DIGEST,
        metrics_sha256=_DIGEST,
        budget_id="budget",
        budget_sha256=_DIGEST,
        status=PerformanceAssessmentStatus.FAIL,
        enforcement="publish",
        checks=(
            PerformanceAssessmentCheck(
                rule_id="duration",
                status="FAIL",
                metric_path="workflow_duration_seconds",
                observed=1300.0,
                threshold=1200.0,
                operator="le",
                unit="seconds",
            ),
        ),
        input_fingerprint_sha256=_DIGEST,
    )

    assert record.status is PerformanceAssessmentStatus.FAIL


def test_eligibility_can_block_economically_valid_result_on_performance() -> None:
    economic = LifecycleRecordReference(record_id="economic-1", sha256=_DIGEST)
    performance = LifecycleRecordReference(record_id="performance-1", sha256=_DIGEST)
    decision = PublicationEligibilityDecision(
        decision_id="eligibility-1",
        contract_id="licitacion_2025_02",
        period="202606",
        run_id="run-1",
        generated_at_utc="2026-08-28T12:02:00+00:00",
        operator="alvaro",
        run_manifest_sha256=_DIGEST,
        economic_validation=economic,
        performance_assessment=performance,
        policy_id="policy",
        policy_sha256=_DIGEST,
        run_verification_status="PASS",
        calculation_complete=True,
        calculation_sealed=True,
        git_clean=True,
        snapshot_immutable=True,
        performance_required=True,
        status=PublicationEligibilityStatus.BLOCKED,
        accepted=False,
        reasons=("performance_assessment_not_passed",),
        input_fingerprint_sha256=_DIGEST,
    )

    assert not decision.accepted
    assert decision.status is PublicationEligibilityStatus.BLOCKED


def test_run_manifest_v2_is_a_projection_not_a_rewritten_calculation_manifest() -> None:
    projection = RunManifestV2(
        manifest_id="lifecycle-1",
        generated_at_utc="2026-08-28T12:03:00+00:00",
        contract_id="licitacion_2025_02",
        period="202606",
        run_id="run-1",
        source_run_manifest_sha256=_DIGEST,
        source_output_set_sha256=_DIGEST,
        calculation_status=RunStatus.COMPLETED,
        calculation_complete=True,
        calculation_sealed=True,
        next_action="validate_economic",
        input_fingerprint_sha256=_DIGEST,
    )

    assert projection.schema_version == "2.0.0"
    assert projection.calculation_status is RunStatus.COMPLETED
    assert projection.economic_validation is None
