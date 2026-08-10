"""Contratos formales para controles productivos MA/DVC."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal
from enum import StrEnum
from pathlib import PurePosixPath
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

VALIDATION_ENGINE_VERSION = "formal_validation_v2"


class StrictValidationModel(BaseModel):
    """Base estricta e inmutable para configuración e informes de control."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        str_strip_whitespace=True,
        validate_default=True,
    )


class ValidationStatus(StrEnum):
    """Estados normalizados de cada control y del informe consolidado."""

    PASS = "PASS"  # noqa: S105 - estado de validacion, no credencial.
    WARNING = "WARNING"
    FAIL = "FAIL"


class ValidationCategory(StrEnum):
    """Categorías institucionales del framework de controles."""

    INPUTS = "inputs"
    CONTRACT = "contract"
    PRICE_MA = "price_ma"
    ENERGY = "energy"
    CALENDAR = "calendar"
    DVC = "dvc"
    PERFORMANCE = "performance"
    RUN_INTEGRITY = "run_integrity"
    COMPATIBILITY = "compatibility"


class WarningPolicy(StrEnum):
    """Tratamiento normativo de un resultado global WARNING."""

    ALLOW = "allow"
    REJECT = "reject"


class ValidationTolerances(StrictValidationModel):
    """Tolerancias numéricas explícitas y versionables."""

    decimal_abs: Decimal = Field(ge=Decimal("0"))
    price_usd_mwh_abs: Decimal = Field(ge=Decimal("0"))
    factor_sum_abs: Decimal = Field(ge=Decimal("0"))
    energy_kwh_abs: Decimal = Field(ge=Decimal("0"))
    energy_mwh_abs: Decimal = Field(ge=Decimal("0"))
    dvc_usd_abs: Decimal = Field(ge=Decimal("0"))


class ValidationScanConfig(StrictValidationModel):
    """Política de lectura eficiente para artefactos voluminosos."""

    sample_first_rows: int = Field(ge=0)
    sample_every_rows: int = Field(gt=0)
    max_examples: int = Field(gt=0)
    encoding: str = Field(min_length=1)
    delimiter: str = Field(min_length=1, max_length=1)
    batch_rows: int = Field(gt=0)
    io_buffer_bytes: int = Field(gt=0)
    min_rows_per_second: float = Field(gt=0)


class RuntimeCompatibilityConfig(StrictValidationModel):
    """Capacidades que el runtime productivo actual puede ejecutar."""

    supported_zone_ids: tuple[str, ...]
    require_exact_zone_set: bool = True
    supports_ma: bool = True
    supports_dvc: bool = True
    supports_power: bool = False
    zone_aggregation_model: Literal["fixed_z2_z3"] = "fixed_z2_z3"

    @model_validator(mode="after")
    def validate_zones(self) -> Self:
        if not self.supported_zone_ids:
            raise ValueError("runtime.supported_zone_ids no puede estar vacío.")
        if len(self.supported_zone_ids) != len(set(self.supported_zone_ids)):
            raise ValueError("runtime.supported_zone_ids contiene duplicados.")
        return self


class ValidationPolicy(StrictValidationModel):
    """Perfil de controles aplicable a una licitación."""

    schema_version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    policy_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_]*$")
    warning_policy: WarningPolicy = WarningPolicy.ALLOW
    official_acceptance_requires_pass: bool = True
    require_clean_run: bool = True
    require_performance_gate: bool = True
    require_postseal_verification: bool = True
    tolerances: ValidationTolerances
    scan: ValidationScanConfig
    runtime: RuntimeCompatibilityConfig

    def accepts(self, status: ValidationStatus, *, official: bool = False) -> bool:
        """Determina si un estado formal satisface esta política."""

        if status == ValidationStatus.FAIL:
            return False
        if official and self.official_acceptance_requires_pass:
            return status == ValidationStatus.PASS
        if status == ValidationStatus.WARNING:
            return self.warning_policy == WarningPolicy.ALLOW
        return True


class ValidationCheck(StrictValidationModel):
    """Resultado auditable de un control individual."""

    check_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_.-]*$")
    category: ValidationCategory
    status: ValidationStatus
    title: str = Field(min_length=1)
    message: str = Field(min_length=1)
    observed: dict[str, Any] = Field(default_factory=dict)
    expected: dict[str, Any] = Field(default_factory=dict)
    tolerance: str | None = None
    source_files: tuple[str, ...] = ()
    duration_seconds: float = Field(default=0.0, ge=0.0)

    @model_validator(mode="after")
    def validate_source_files(self) -> Self:
        for value in self.source_files:
            path = PurePosixPath(value)
            windows_absolute = len(value) >= 3 and value[1:3] == ":/"
            if path.is_absolute() or windows_absolute or ".." in path.parts or "\\" in value:
                raise ValueError(f"Ruta de evidencia no portable: {value!r}.")
        return self


class ValidationSummary(StrictValidationModel):
    """Conteos consolidados por estado y categoría."""

    total: int = Field(ge=0)
    passed: int = Field(ge=0)
    warnings: int = Field(ge=0)
    failed: int = Field(ge=0)
    by_category: dict[str, dict[str, int]]

    @model_validator(mode="after")
    def validate_counts(self) -> Self:
        if self.total != self.passed + self.warnings + self.failed:
            raise ValueError("Los conteos del resumen de validación no cuadran.")
        return self


class ValidationDecision(StrictValidationModel):
    """Decisión operacional separada de los resultados de controles."""

    preseal_eligible: bool
    formal_status_accepted: bool
    performance_gate_passed: bool | None
    clean_run: bool | None
    postseal_verification_status: Literal["PASS", "FAIL", "PENDING"] = "PENDING"
    publishable: bool
    reasons: tuple[str, ...] = ()

    @model_validator(mode="after")
    def validate_publishable(self) -> Self:
        required = (
            self.preseal_eligible
            and self.formal_status_accepted
            and self.performance_gate_passed is True
            and self.clean_run is True
            and self.postseal_verification_status == "PASS"
        )
        if self.publishable != required:
            raise ValueError("publishable no coincide con los gates declarados.")
        return self


class ValidationReport(StrictValidationModel):
    """Informe formal de integridad y conciliación de una corrida."""

    schema_version: Literal["1.0.0"] = "1.0.0"
    report_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    contract_id: str = Field(min_length=1)
    tender_id: str = Field(min_length=1)
    period: str = Field(pattern=r"^\d{6}$")
    run_id: str | None = None
    generated_at_utc: str
    status: ValidationStatus
    policy_id: str = Field(min_length=1)
    policy_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    engine_version: str = Field(default=VALIDATION_ENGINE_VERSION, min_length=1)
    artifact_set_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    duration_seconds: float = Field(ge=0.0)
    rows_scanned: int = Field(ge=0)
    rows_per_second: float | None = Field(default=None, ge=0.0)
    checks: tuple[ValidationCheck, ...]
    summary: ValidationSummary
    decision: ValidationDecision
    performance_gate: dict[str, Any] | None = None
    output_files: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def validate_report(self) -> Self:
        derived = derive_validation_status(self.checks)
        if self.status != derived:
            raise ValueError(f"Estado inconsistente: declarado={self.status}, derivado={derived}.")
        if self.summary != summarize_checks(self.checks):
            raise ValueError("El resumen no coincide con los controles declarados.")
        for value in self.output_files.values():
            path = PurePosixPath(value)
            windows_absolute = len(value) >= 3 and value[1:3] == ":/"
            if path.is_absolute() or windows_absolute or ".." in path.parts or "\\" in value:
                raise ValueError(f"Ruta de salida no portable: {value!r}.")
        return self

    @property
    def passed(self) -> bool:
        return self.status != ValidationStatus.FAIL

    @property
    def publishable(self) -> bool:
        return self.decision.publishable


def derive_validation_status(
    checks: tuple[ValidationCheck, ...] | list[ValidationCheck],
) -> ValidationStatus:
    """Deriva el estado global con precedencia FAIL > WARNING > PASS."""

    statuses = {check.status for check in checks}
    if ValidationStatus.FAIL in statuses:
        return ValidationStatus.FAIL
    if ValidationStatus.WARNING in statuses:
        return ValidationStatus.WARNING
    return ValidationStatus.PASS


def summarize_checks(
    checks: tuple[ValidationCheck, ...] | list[ValidationCheck],
) -> ValidationSummary:
    """Construye conteos determinísticos para JSON, CSV y Excel."""

    status_counts = Counter(check.status for check in checks)
    category_counts: dict[str, dict[str, int]] = {}
    for category in ValidationCategory:
        items = [check for check in checks if check.category == category]
        category_counts[category.value] = {
            status.value: sum(1 for check in items if check.status == status)
            for status in ValidationStatus
        }
    return ValidationSummary(
        total=len(checks),
        passed=status_counts[ValidationStatus.PASS],
        warnings=status_counts[ValidationStatus.WARNING],
        failed=status_counts[ValidationStatus.FAIL],
        by_category=category_counts,
    )


__all__ = [
    "VALIDATION_ENGINE_VERSION",
    "RuntimeCompatibilityConfig",
    "ValidationCategory",
    "ValidationCheck",
    "ValidationDecision",
    "ValidationPolicy",
    "ValidationReport",
    "ValidationScanConfig",
    "ValidationStatus",
    "ValidationSummary",
    "ValidationTolerances",
    "WarningPolicy",
    "derive_validation_status",
    "summarize_checks",
]
