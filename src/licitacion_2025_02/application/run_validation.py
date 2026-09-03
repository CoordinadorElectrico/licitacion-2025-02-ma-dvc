"""Validación independiente de corridas selladas antes de publicación."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal

from ..domain.lifecycle import PublicationEligibilityDecision
from ..domain.period import Period, parse_period
from ..domain.runs import RunManifest, RunStatus, SnapshotMode, VerificationReport
from ..domain.validation import ValidationDecision, ValidationReport
from ..infrastructure.lifecycle_repository import LifecycleRepository
from ..infrastructure.run_repository import RunRepository
from .project_configuration import ProjectConfiguration, load_project_configuration


@dataclass(frozen=True, slots=True)
class SealedRunValidationResult:
    """Resultado consolidado de verificación criptográfica y formal."""

    status: Literal["PASS", "FAIL"]
    run_id: str
    run_dir: Path
    publishable: bool
    decision: ValidationDecision
    verification: VerificationReport
    formal_report: ValidationReport | None
    errors: tuple[str, ...]

    @property
    def passed(self) -> bool:
        return self.status == "PASS"

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["run_dir"] = self.run_dir.as_posix()
        payload["decision"] = self.decision.model_dump(mode="json")
        payload["verification"] = self.verification.model_dump(mode="json")
        payload["formal_report"] = (
            None if self.formal_report is None else self.formal_report.model_dump(mode="json")
        )
        return payload


def _effective_project(project: ProjectConfiguration, run_dir: Path) -> ProjectConfiguration:
    contract_path = run_dir / "inputs" / "effective" / "config" / "contracts" / "contract.toml"
    if not contract_path.is_file():
        return project
    return load_project_configuration(project.repo_root, contract_path=contract_path)


def _load_formal_report(run_dir: Path) -> ValidationReport | None:
    path = run_dir / "validation" / "validation_report.json"
    if not path.is_file():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    return ValidationReport.model_validate(payload)


def validate_sealed_run(
    project: ProjectConfiguration,
    period: str | Period,
    run_id: str,
    *,
    runs_root: Path | None = None,
) -> SealedRunValidationResult:
    """Exige manifest, verificación, controles formales y gates de publicación."""

    parsed = parse_period(period)
    repository = RunRepository(project.repo_root, runs_root)
    run_dir = repository.resolve_run(project.contract.contract_id, parsed.yyyymm, run_id)
    verification = repository.verify_run(run_dir)
    manifest: RunManifest = repository.load_manifest(run_dir)
    effective = _effective_project(project, run_dir)
    formal_error: str | None = None
    try:
        formal = _load_formal_report(run_dir)
    except (OSError, ValueError) as exc:
        formal = None
        formal_error = str(exc)
    errors: list[str] = []
    if formal_error is not None:
        errors.append("formal_validation_invalid")

    if not verification.passed:
        errors.append("postseal_verification_failed")
    if not manifest.sealed:
        errors.append("manifest_not_sealed")
    if not manifest.complete or not manifest.options.full_run:
        errors.append("run_not_complete")
    legacy_publishable = manifest.status == RunStatus.VALIDATED and manifest.publishable
    lifecycle_eligibility: PublicationEligibilityDecision | None = None
    if not legacy_publishable:
        latest = LifecycleRepository(repository.runs_root).latest(
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            kind="publication_eligibility",
            model_type=PublicationEligibilityDecision,
        )
        if latest is None:
            errors.append("publication_eligibility_missing")
        else:
            lifecycle_eligibility = latest[1]
            if not lifecycle_eligibility.accepted:
                errors.extend(lifecycle_eligibility.reasons or ("publication_eligibility_blocked",))
            if lifecycle_eligibility.run_manifest_sha256 != verification.manifest_sha256:
                errors.append("publication_eligibility_manifest_mismatch")
    if not manifest.git.available or manifest.git.dirty:
        errors.append("git_not_clean")
    if manifest.options.snapshot_mode != SnapshotMode.CONTENT_STORE:
        errors.append("snapshot_not_content_store")

    performance = manifest.metrics.get("performance_gate")
    performance_passed = (
        lifecycle_eligibility.accepted
        if lifecycle_eligibility is not None
        else (
            isinstance(performance, dict)
            and str(performance.get("status", "FAIL")).upper() == "PASS"
        )
    )
    if effective.validation.require_performance_gate and not performance_passed:
        errors.append("performance_gate_failed")

    formal_accepted = False
    if formal is None:
        errors.append("formal_validation_missing")
    else:
        if formal.run_id != manifest.run_id or formal.period != manifest.period:
            errors.append("formal_validation_identity_mismatch")
        formal_accepted = effective.validation.accepts(formal.status, official=True)
        if not formal_accepted:
            errors.append(f"formal_validation_{formal.status.value.lower()}")

    postseal_status: Literal["PASS", "FAIL"] = "PASS" if verification.passed else "FAIL"
    preseal_eligible = legacy_publishable or (
        lifecycle_eligibility is not None and lifecycle_eligibility.accepted
    )
    publishable = (
        preseal_eligible
        and formal_accepted
        and performance_passed
        and not manifest.git.dirty
        and postseal_status == "PASS"
        and not errors
    )
    decision = ValidationDecision(
        preseal_eligible=preseal_eligible,
        formal_status_accepted=formal_accepted,
        performance_gate_passed=performance_passed,
        clean_run=manifest.git.available and not manifest.git.dirty,
        postseal_verification_status=postseal_status,
        publishable=publishable,
        reasons=tuple(errors),
    )
    return SealedRunValidationResult(
        status="PASS" if publishable else "FAIL",
        run_id=manifest.run_id,
        run_dir=run_dir,
        publishable=publishable,
        decision=decision,
        verification=verification,
        formal_report=formal,
        errors=tuple(errors),
    )


__all__ = ["SealedRunValidationResult", "validate_sealed_run"]
