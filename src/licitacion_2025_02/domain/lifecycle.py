"""Contratos inmutables para el lifecycle posterior al cálculo mensual."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .runs import RunStatus


class StrictLifecycleModel(BaseModel):
    """Base estricta e inmutable para registros append-only del lifecycle."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )


class LifecycleRecordReference(StrictLifecycleModel):
    """Referencia verificable a otro registro inmutable del lifecycle."""

    record_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class EconomicValidationStatus(StrEnum):
    PASS = "PASS"  # noqa: S105 - estado, no credencial.
    FAIL = "FAIL"


class PerformanceAssessmentStatus(StrEnum):
    PASS = "PASS"  # noqa: S105 - estado, no credencial.
    FAIL = "FAIL"


class PublicationEligibilityStatus(StrEnum):
    ELIGIBLE = "ELIGIBLE"
    BLOCKED = "BLOCKED"


class PackageRecordStatus(StrEnum):
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"


class PerformanceAssessmentCheck(StrictLifecycleModel):
    """Resultado congelado de una regla de presupuesto de rendimiento."""

    rule_id: str = Field(min_length=1)
    status: Literal["PASS", "FAIL", "MISSING"]
    metric_path: str = Field(min_length=1)
    observed: float | None = None
    threshold: float
    operator: Literal["ge", "le"]
    unit: str = Field(min_length=1)


class EconomicValidationRecord(StrictLifecycleModel):
    """Decisión económica/funcional independiente del rendimiento operacional."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    record_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    contract_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    period: str = Field(pattern=r"^\d{6}$")
    run_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    generated_at_utc: str = Field(min_length=1)
    operator: str = Field(min_length=1)
    run_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    output_set_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    verification_status: Literal["PASS", "FAIL"]
    formal_report_id: str | None = None
    formal_report_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    formal_status: Literal["PASS", "WARNING", "FAIL", "MISSING", "INVALID"]
    status: EconomicValidationStatus
    reasons: tuple[str, ...] = ()
    input_fingerprint_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_status(self) -> Self:
        passed = (
            self.verification_status == "PASS"
            and self.formal_status in {"PASS", "WARNING"}
            and not self.reasons
        )
        if (self.status == EconomicValidationStatus.PASS) != passed:
            raise ValueError("status económico no coincide con la evidencia declarada.")
        if (self.formal_report_id is None) != (self.formal_report_sha256 is None):
            raise ValueError("formal_report_id y formal_report_sha256 deben declararse juntos.")
        return self


class PerformanceAssessmentRecord(StrictLifecycleModel):
    """Evaluación inmutable del presupuesto sin recalcular MA ni DVC."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    assessment_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    contract_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    period: str = Field(pattern=r"^\d{6}$")
    run_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    generated_at_utc: str = Field(min_length=1)
    operator: str = Field(min_length=1)
    source: Literal["recorded_metrics"] = "recorded_metrics"
    reason: str = Field(min_length=1)
    run_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    metrics_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    budget_id: str = Field(min_length=1)
    budget_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: PerformanceAssessmentStatus
    enforcement: str = Field(min_length=1)
    checks: tuple[PerformanceAssessmentCheck, ...]
    supersedes_assessment_id: str | None = None
    input_fingerprint_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_status(self) -> Self:
        passed = bool(self.checks) and all(check.status == "PASS" for check in self.checks)
        if (self.status == PerformanceAssessmentStatus.PASS) != passed:
            raise ValueError("status de performance no coincide con sus checks.")
        return self


class PublicationEligibilityDecision(StrictLifecycleModel):
    """Decisión inmutable que gobierna si una corrida puede publicarse."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    decision_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    contract_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    period: str = Field(pattern=r"^\d{6}$")
    run_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    generated_at_utc: str = Field(min_length=1)
    operator: str = Field(min_length=1)
    run_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    economic_validation: LifecycleRecordReference
    performance_assessment: LifecycleRecordReference | None = None
    policy_id: str = Field(min_length=1)
    policy_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    run_verification_status: Literal["PASS", "FAIL"]
    calculation_complete: bool
    calculation_sealed: bool
    git_clean: bool
    snapshot_immutable: bool
    performance_required: bool
    status: PublicationEligibilityStatus
    accepted: bool
    reasons: tuple[str, ...] = ()
    input_fingerprint_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_decision(self) -> Self:
        required = (
            self.run_verification_status == "PASS"
            and self.calculation_complete
            and self.calculation_sealed
            and self.git_clean
            and self.snapshot_immutable
            and not self.reasons
            and (not self.performance_required or self.performance_assessment is not None)
        )
        if self.accepted != required:
            raise ValueError("accepted no coincide con los gates declarados.")
        expected_status = (
            PublicationEligibilityStatus.ELIGIBLE
            if self.accepted
            else PublicationEligibilityStatus.BLOCKED
        )
        if self.status != expected_status:
            raise ValueError("status de elegibilidad no coincide con accepted.")
        return self


class PackageRecord(StrictLifecycleModel):
    """Registro inmutable de un paquete oficial construido y verificado."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    record_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    contract_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    period: str = Field(pattern=r"^\d{6}$")
    run_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    generated_at_utc: str = Field(min_length=1)
    operator: str = Field(min_length=1)
    publication_id: str = Field(min_length=1)
    publication_eligibility: LifecycleRecordReference
    package_id: str = Field(min_length=1)
    archive_name: str = Field(min_length=1)
    archive_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    archive_size_bytes: int = Field(ge=0)
    sidecar_name: str = Field(min_length=1)
    package_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    package_content_set_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    verification_status: Literal["PASS", "FAIL"]
    status: PackageRecordStatus
    input_fingerprint_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_status(self) -> Self:
        expected = (
            PackageRecordStatus.VERIFIED
            if self.verification_status == "PASS"
            else PackageRecordStatus.FAILED
        )
        if self.status != expected:
            raise ValueError("status del paquete no coincide con su verificación.")
        return self


class RunManifestV2(StrictLifecycleModel):
    """Proyección append-only del estado desacoplado de una corrida v1 sellada."""

    schema_version: Literal["2.0.0"] = "2.0.0"
    manifest_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    generated_at_utc: str = Field(min_length=1)
    contract_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    period: str = Field(pattern=r"^\d{6}$")
    run_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    source_manifest_schema_version: Literal["1.0.0"] = "1.0.0"
    source_run_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_output_set_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    calculation_status: RunStatus
    calculation_complete: bool
    calculation_sealed: bool
    economic_validation: LifecycleRecordReference | None = None
    economic_status: EconomicValidationStatus | None = None
    performance_assessment: LifecycleRecordReference | None = None
    performance_status: PerformanceAssessmentStatus | None = None
    publication_eligibility: LifecycleRecordReference | None = None
    publication_eligibility_status: PublicationEligibilityStatus | None = None
    publication_id: str | None = None
    publication_status: Literal["PUBLISHED"] | None = None
    package_record: LifecycleRecordReference | None = None
    package_status: PackageRecordStatus | None = None
    next_action: str = Field(min_length=1)
    input_fingerprint_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def validate_references(self) -> Self:
        pairs = (
            (self.economic_validation, self.economic_status, "economic_validation"),
            (self.performance_assessment, self.performance_status, "performance_assessment"),
            (
                self.publication_eligibility,
                self.publication_eligibility_status,
                "publication_eligibility",
            ),
            (self.package_record, self.package_status, "package_record"),
        )
        for reference, status, name in pairs:
            if (reference is None) != (status is None):
                raise ValueError(f"{name} y su status deben declararse juntos.")
        if (self.publication_id is None) != (self.publication_status is None):
            raise ValueError("publication_id y publication_status deben declararse juntos.")
        return self


__all__ = [
    "EconomicValidationRecord",
    "EconomicValidationStatus",
    "LifecycleRecordReference",
    "PackageRecord",
    "PackageRecordStatus",
    "PerformanceAssessmentCheck",
    "PerformanceAssessmentRecord",
    "PerformanceAssessmentStatus",
    "PublicationEligibilityDecision",
    "PublicationEligibilityStatus",
    "RunManifestV2",
]
