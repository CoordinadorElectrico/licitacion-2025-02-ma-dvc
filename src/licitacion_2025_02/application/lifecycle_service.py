"""Servicios de validación, performance y elegibilidad desacoplados del cálculo."""

from __future__ import annotations

import json
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Any, Literal, cast

from pydantic import BaseModel

from ..domain.lifecycle import (
    EconomicValidationRecord,
    EconomicValidationStatus,
    LifecycleRecordReference,
    PackageRecord,
    PackageRecordStatus,
    PerformanceAssessmentCheck,
    PerformanceAssessmentRecord,
    PerformanceAssessmentStatus,
    PublicationEligibilityDecision,
    PublicationEligibilityStatus,
    RunManifestV2,
)
from ..domain.runs import PublicationRecord, RunManifest, SnapshotMode
from ..domain.validation import (
    ValidationCategory,
    ValidationReport,
    derive_validation_status,
)
from ..infrastructure.hashing import sha256_bytes, sha256_file, sha256_text
from ..infrastructure.lifecycle_repository import LifecycleRepository
from ..infrastructure.run_repository import RunRepository
from .performance_gate import evaluate_performance_budget, load_performance_budget
from .project_configuration import ProjectConfiguration, load_project_configuration

_RECORD_ID_LOCK = Lock()
_LAST_RECORD_INSTANT: datetime | None = None


@dataclass(frozen=True, slots=True)
class StoredLifecycleRecord[RecordT: BaseModel]:
    """Registro tipado acompañado por su ruta y huella."""

    record: RecordT
    path: Path
    sha256: str
    reused: bool = False

    @property
    def reference(self) -> LifecycleRecordReference:
        record_id = _record_id(self.record)
        return LifecycleRecordReference(record_id=record_id, sha256=self.sha256)


@dataclass(frozen=True, slots=True)
class LifecycleState:
    """Vista derivada del estado actual sin modificar la corrida sellada."""

    manifest: RunManifest
    manifest_sha256: str
    economic: StoredLifecycleRecord[EconomicValidationRecord] | None
    performance: StoredLifecycleRecord[PerformanceAssessmentRecord] | None
    eligibility: StoredLifecycleRecord[PublicationEligibilityDecision] | None
    publication: PublicationRecord | None
    package: StoredLifecycleRecord[PackageRecord] | None
    projection: StoredLifecycleRecord[RunManifestV2] | None


def _record_id(record: BaseModel) -> str:
    for field in ("record_id", "assessment_id", "decision_id", "manifest_id"):
        value = getattr(record, field, None)
        if isinstance(value, str) and value:
            return value
    raise TypeError(f"El registro {type(record).__name__} no expone un identificador soportado.")


def _canonical_sha256(payload: object) -> str:
    return sha256_text(
        json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    )


def _record_id_for(prefix: str, fingerprint: str) -> str:
    global _LAST_RECORD_INSTANT

    with _RECORD_ID_LOCK:
        instant = datetime.now(UTC)
        if _LAST_RECORD_INSTANT is not None and instant <= _LAST_RECORD_INSTANT:
            instant = _LAST_RECORD_INSTANT + timedelta(microseconds=1)
        _LAST_RECORD_INSTANT = instant

    timestamp = instant.strftime("%Y%m%dT%H%M%S%fZ")
    return f"{prefix}-{timestamp}-{fingerprint[:12]}"


def _load_validation_report(path: Path) -> ValidationReport | None:
    if not path.is_file():
        return None
    return ValidationReport.model_validate_json(path.read_bytes())


def _effective_project(project: ProjectConfiguration, run_dir: Path) -> ProjectConfiguration:
    contract = run_dir / "inputs" / "effective" / "config" / "contracts" / "contract.toml"
    if contract.is_file():
        return load_project_configuration(project.repo_root, contract_path=contract)
    return project


class LifecycleService:
    """Gobierna registros append-only posteriores al sellado del cálculo."""

    def __init__(
        self,
        project: ProjectConfiguration,
        *,
        runs_root: Path | None = None,
    ) -> None:
        self.project = project
        self.run_repository = RunRepository(project.repo_root, runs_root)
        self.repository = LifecycleRepository(self.run_repository.runs_root)

    def _run(self, period: str, run_id: str) -> tuple[Path, RunManifest, str]:
        run_dir = self.run_repository.resolve_run(
            self.project.contract.contract_id,
            period,
            run_id,
        )
        manifest = self.run_repository.load_manifest(run_dir)
        digest = sha256_file(run_dir / "run_manifest.json")
        return run_dir, manifest, digest

    def economic_validation(
        self,
        period: str,
        run_id: str,
        *,
        reuse_equivalent: bool = True,
    ) -> StoredLifecycleRecord[EconomicValidationRecord]:
        """Valida economía/integridad sin considerar rendimiento ni publicación."""

        run_dir, manifest, manifest_sha = self._run(period, run_id)
        verification = self.run_repository.verify_run(run_dir)
        effective = _effective_project(self.project, run_dir)
        formal_path = run_dir / "validation" / "validation_report.json"
        formal: ValidationReport | None
        formal_invalid = False
        try:
            formal = _load_validation_report(formal_path)
        except (OSError, UnicodeDecodeError, ValueError):
            formal = None
            formal_invalid = True

        reasons: list[str] = []
        if not verification.passed:
            reasons.append("postseal_verification_failed")
        if not manifest.sealed:
            reasons.append("calculation_not_sealed")
        if not manifest.complete or not manifest.options.full_run:
            reasons.append("calculation_not_complete")

        formal_report_id: str | None = None
        formal_report_sha: str | None = None
        formal_status: Literal["PASS", "WARNING", "FAIL", "MISSING", "INVALID"]
        if formal_invalid:
            formal_status = "INVALID"
            reasons.append("formal_validation_invalid")
        elif formal is None:
            formal_status = "MISSING"
            reasons.append("formal_validation_missing")
        else:
            formal_report_id = formal.report_id
            formal_report_sha = sha256_file(formal_path)
            if formal.run_id != manifest.run_id or formal.period != manifest.period:
                reasons.append("formal_validation_identity_mismatch")
            economic_checks = tuple(
                check
                for check in formal.checks
                if check.category != ValidationCategory.PERFORMANCE
                and check.check_id != "run_integrity.preseal_eligibility"
            )
            derived = derive_validation_status(economic_checks)
            formal_status = derived.value
            if not effective.validation.accepts(derived, official=True):
                reasons.append(f"economic_validation_{derived.value.lower()}")

        fingerprint = _canonical_sha256(
            {
                "run_manifest_sha256": manifest_sha,
                "output_set_sha256": manifest.output_set_sha256,
                "verification_status": verification.status,
                "formal_report_sha256": formal_report_sha,
                "formal_status": formal_status,
                "policy_sha256": sha256_file(effective.validation_path),
            }
        )
        if reuse_equivalent:
            existing = self.repository.find_by_fingerprint(
                contract_id=manifest.contract_id,
                period=manifest.period,
                run_id=manifest.run_id,
                kind="economic_validations",
                model_type=EconomicValidationRecord,
                fingerprint=fingerprint,
            )
            if existing is not None:
                path, record = existing
                return StoredLifecycleRecord(record, path, sha256_file(path), reused=True)

        status = EconomicValidationStatus.PASS if not reasons else EconomicValidationStatus.FAIL
        record = EconomicValidationRecord(
            record_id=_record_id_for("economic", fingerprint),
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            generated_at_utc=datetime.now(UTC).isoformat(timespec="seconds"),
            operator=manifest.runtime.operator,
            run_manifest_sha256=manifest_sha,
            output_set_sha256=manifest.output_set_sha256,
            verification_status=verification.status,
            formal_report_id=formal_report_id,
            formal_report_sha256=formal_report_sha,
            formal_status=formal_status,
            status=status,
            reasons=tuple(reasons),
            input_fingerprint_sha256=fingerprint,
        )
        path, digest = self.repository.append(
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            kind="economic_validations",
            record_id=record.record_id,
            record=record,
        )
        return StoredLifecycleRecord(record, path, digest)

    def assess_performance(
        self,
        period: str,
        run_id: str,
        *,
        reason: str = "manual_reevaluation",
        reuse_equivalent: bool = False,
    ) -> StoredLifecycleRecord[PerformanceAssessmentRecord]:
        """Reevalúa métricas selladas sin ejecutar ninguna etapa económica."""

        run_dir, manifest, manifest_sha = self._run(period, run_id)
        budget_path = run_dir / "inputs" / "effective" / "config" / "performance" / "budgets.toml"
        budget = load_performance_budget(budget_path)
        report = evaluate_performance_budget(manifest.metrics, budget)
        metrics_sha = _canonical_sha256(manifest.metrics)
        budget_sha = sha256_file(budget_path)
        fingerprint = _canonical_sha256(
            {
                "run_manifest_sha256": manifest_sha,
                "metrics_sha256": metrics_sha,
                "budget_sha256": budget_sha,
                "budget_id": budget.budget_id,
            }
        )
        if reuse_equivalent:
            existing = self.repository.find_by_fingerprint(
                contract_id=manifest.contract_id,
                period=manifest.period,
                run_id=manifest.run_id,
                kind="performance_assessments",
                model_type=PerformanceAssessmentRecord,
                fingerprint=fingerprint,
            )
            if existing is not None:
                path, record = existing
                return StoredLifecycleRecord(record, path, sha256_file(path), reused=True)

        latest = self.repository.latest(
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            kind="performance_assessments",
            model_type=PerformanceAssessmentRecord,
        )
        checks = tuple(
            PerformanceAssessmentCheck(
                rule_id=check.rule_id,
                status=check.status,
                metric_path=check.metric_path,
                observed=check.observed,
                threshold=check.threshold,
                operator=cast(Literal["ge", "le"], check.operator),
                unit=check.unit,
            )
            for check in report.checks
        )
        record = PerformanceAssessmentRecord(
            assessment_id=_record_id_for("performance", fingerprint),
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            generated_at_utc=datetime.now(UTC).isoformat(timespec="seconds"),
            operator=manifest.runtime.operator,
            reason=reason,
            run_manifest_sha256=manifest_sha,
            metrics_sha256=metrics_sha,
            budget_id=report.budget_id,
            budget_sha256=budget_sha,
            status=(
                PerformanceAssessmentStatus.PASS
                if report.passed
                else PerformanceAssessmentStatus.FAIL
            ),
            enforcement=report.enforcement,
            checks=checks,
            supersedes_assessment_id=(None if latest is None else latest[1].assessment_id),
            input_fingerprint_sha256=fingerprint,
        )
        path, digest = self.repository.append(
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            kind="performance_assessments",
            record_id=record.assessment_id,
            record=record,
        )
        return StoredLifecycleRecord(record, path, digest)

    def decide_publication_eligibility(
        self,
        period: str,
        run_id: str,
        *,
        economic: StoredLifecycleRecord[EconomicValidationRecord] | None = None,
        performance: StoredLifecycleRecord[PerformanceAssessmentRecord] | None = None,
        reuse_equivalent: bool = True,
    ) -> StoredLifecycleRecord[PublicationEligibilityDecision]:
        """Combina gates independientes y emite una decisión append-only."""

        run_dir, manifest, manifest_sha = self._run(period, run_id)
        effective = _effective_project(self.project, run_dir)
        verification = self.run_repository.verify_run(run_dir)
        economic_record = economic or self._latest_economic(manifest)
        performance_record = performance or self._latest_performance(manifest)

        reasons: list[str] = []
        if economic_record.record.status != EconomicValidationStatus.PASS:
            reasons.append("economic_validation_not_passed")
        if effective.validation.require_performance_gate:
            if performance_record is None:
                reasons.append("performance_assessment_missing")
            elif performance_record.record.status != PerformanceAssessmentStatus.PASS:
                reasons.append("performance_assessment_not_passed")
        if not verification.passed:
            reasons.append("postseal_verification_failed")
        if not manifest.complete or not manifest.options.full_run:
            reasons.append("calculation_not_complete")
        if not manifest.sealed:
            reasons.append("calculation_not_sealed")
        if not manifest.git.available or manifest.git.dirty:
            reasons.append("git_not_clean")
        if manifest.options.snapshot_mode != SnapshotMode.CONTENT_STORE:
            reasons.append("snapshot_not_immutable")

        performance_ref = None if performance_record is None else performance_record.reference
        fingerprint = _canonical_sha256(
            {
                "run_manifest_sha256": manifest_sha,
                "economic": economic_record.reference.model_dump(mode="json"),
                "performance": (
                    None if performance_ref is None else performance_ref.model_dump(mode="json")
                ),
                "policy_sha256": sha256_file(effective.validation_path),
                "verification_status": verification.status,
                "reasons": reasons,
            }
        )
        if reuse_equivalent:
            existing = self.repository.find_by_fingerprint(
                contract_id=manifest.contract_id,
                period=manifest.period,
                run_id=manifest.run_id,
                kind="publication_eligibility",
                model_type=PublicationEligibilityDecision,
                fingerprint=fingerprint,
            )
            if existing is not None:
                path, record = existing
                return StoredLifecycleRecord(record, path, sha256_file(path), reused=True)

        accepted = not reasons
        record = PublicationEligibilityDecision(
            decision_id=_record_id_for("eligibility", fingerprint),
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            generated_at_utc=datetime.now(UTC).isoformat(timespec="seconds"),
            operator=manifest.runtime.operator,
            run_manifest_sha256=manifest_sha,
            economic_validation=economic_record.reference,
            performance_assessment=performance_ref,
            policy_id=effective.validation.policy_id,
            policy_sha256=sha256_file(effective.validation_path),
            run_verification_status=verification.status,
            calculation_complete=manifest.complete and manifest.options.full_run,
            calculation_sealed=manifest.sealed,
            git_clean=manifest.git.available and not manifest.git.dirty,
            snapshot_immutable=manifest.options.snapshot_mode == SnapshotMode.CONTENT_STORE,
            performance_required=effective.validation.require_performance_gate,
            status=(
                PublicationEligibilityStatus.ELIGIBLE
                if accepted
                else PublicationEligibilityStatus.BLOCKED
            ),
            accepted=accepted,
            reasons=tuple(reasons),
            input_fingerprint_sha256=fingerprint,
        )
        path, digest = self.repository.append(
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            kind="publication_eligibility",
            record_id=record.decision_id,
            record=record,
        )
        return StoredLifecycleRecord(record, path, digest)

    def package_record(
        self,
        *,
        manifest: RunManifest,
        eligibility: StoredLifecycleRecord[PublicationEligibilityDecision],
        publication: PublicationRecord,
        package_manifest: Mapping[str, Any],
        archive: Path,
        archive_sha256: str,
        sidecar: Path,
        verification_status: str,
        reuse_equivalent: bool = True,
    ) -> StoredLifecycleRecord[PackageRecord]:
        """Registra un package ya construido; no construye ni modifica el ZIP."""

        with zipfile.ZipFile(archive) as package_zip:
            package_manifest_bytes = package_zip.read("manifest/package_manifest.json")
        package_manifest_sha = sha256_bytes(package_manifest_bytes)
        content_set = str(package_manifest["package_content_set_sha256"])
        fingerprint = _canonical_sha256(
            {
                "run_id": manifest.run_id,
                "publication_id": publication.publication_id,
                "eligibility": eligibility.reference.model_dump(mode="json"),
                "archive_sha256": archive_sha256,
                "package_manifest_sha256": package_manifest_sha,
            }
        )
        if reuse_equivalent:
            existing = self.repository.find_by_fingerprint(
                contract_id=manifest.contract_id,
                period=manifest.period,
                run_id=manifest.run_id,
                kind="packages",
                model_type=PackageRecord,
                fingerprint=fingerprint,
            )
            if existing is not None:
                path, record = existing
                return StoredLifecycleRecord(record, path, sha256_file(path), reused=True)

        record = PackageRecord(
            record_id=_record_id_for("package", fingerprint),
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            generated_at_utc=datetime.now(UTC).isoformat(timespec="seconds"),
            operator=manifest.runtime.operator,
            publication_id=publication.publication_id,
            publication_eligibility=eligibility.reference,
            package_id=str(package_manifest["package_id"]),
            archive_name=archive.name,
            archive_sha256=archive_sha256,
            archive_size_bytes=archive.stat().st_size,
            sidecar_name=sidecar.name,
            package_manifest_sha256=package_manifest_sha,
            package_content_set_sha256=content_set,
            verification_status=("PASS" if verification_status == "PASS" else "FAIL"),
            status=(
                PackageRecordStatus.VERIFIED
                if verification_status == "PASS"
                else PackageRecordStatus.FAILED
            ),
            input_fingerprint_sha256=fingerprint,
        )
        path, digest = self.repository.append(
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            kind="packages",
            record_id=record.record_id,
            record=record,
        )
        return StoredLifecycleRecord(record, path, digest)

    def snapshot(
        self,
        period: str,
        run_id: str,
        *,
        reuse_equivalent: bool = True,
    ) -> StoredLifecycleRecord[RunManifestV2]:
        """Genera una proyección v2 append-only de los registros vigentes."""

        _, manifest, manifest_sha = self._run(period, run_id)
        economic = self._latest_economic_optional(manifest)
        performance = self._latest_performance(manifest)
        eligibility = self._latest_eligibility(manifest)
        package = self._latest_package(manifest)
        publication = self._publication(manifest)

        if package is not None:
            next_action = "completed"
        elif publication is not None:
            next_action = "package"
        elif eligibility is not None and eligibility.record.accepted:
            next_action = "publish"
        elif economic is None:
            next_action = "validate_economic"
        elif economic.record.status != EconomicValidationStatus.PASS:
            next_action = "resolve_economic_validation"
        elif performance is None:
            next_action = "assess_performance"
        elif performance.record.status != PerformanceAssessmentStatus.PASS:
            next_action = "reevaluate_performance"
        else:
            next_action = "decide_publication_eligibility"

        payload = {
            "run_manifest_sha256": manifest_sha,
            "economic": None if economic is None else economic.reference.model_dump(mode="json"),
            "performance": (
                None if performance is None else performance.reference.model_dump(mode="json")
            ),
            "eligibility": (
                None if eligibility is None else eligibility.reference.model_dump(mode="json")
            ),
            "publication_id": None if publication is None else publication.publication_id,
            "package": None if package is None else package.reference.model_dump(mode="json"),
        }
        fingerprint = _canonical_sha256(payload)
        if reuse_equivalent:
            existing = self.repository.find_by_fingerprint(
                contract_id=manifest.contract_id,
                period=manifest.period,
                run_id=manifest.run_id,
                kind="run_manifests_v2",
                model_type=RunManifestV2,
                fingerprint=fingerprint,
            )
            if existing is not None:
                path, record = existing
                return StoredLifecycleRecord(record, path, sha256_file(path), reused=True)

        record = RunManifestV2(
            manifest_id=_record_id_for("lifecycle", fingerprint),
            generated_at_utc=datetime.now(UTC).isoformat(timespec="seconds"),
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            source_run_manifest_sha256=manifest_sha,
            source_output_set_sha256=manifest.output_set_sha256,
            calculation_status=manifest.status,
            calculation_complete=manifest.complete,
            calculation_sealed=manifest.sealed,
            economic_validation=None if economic is None else economic.reference,
            economic_status=None if economic is None else economic.record.status,
            performance_assessment=None if performance is None else performance.reference,
            performance_status=None if performance is None else performance.record.status,
            publication_eligibility=None if eligibility is None else eligibility.reference,
            publication_eligibility_status=(
                None if eligibility is None else eligibility.record.status
            ),
            publication_id=None if publication is None else publication.publication_id,
            publication_status=None if publication is None else "PUBLISHED",
            package_record=None if package is None else package.reference,
            package_status=None if package is None else package.record.status,
            next_action=next_action,
            input_fingerprint_sha256=fingerprint,
        )
        path, digest = self.repository.append(
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            kind="run_manifests_v2",
            record_id=record.manifest_id,
            record=record,
        )
        return StoredLifecycleRecord(record, path, digest)

    def state(self, period: str, run_id: str) -> LifecycleState:
        run_dir, manifest, manifest_sha = self._run(period, run_id)
        del run_dir
        return LifecycleState(
            manifest=manifest,
            manifest_sha256=manifest_sha,
            economic=self._latest_economic_optional(manifest),
            performance=self._latest_performance(manifest),
            eligibility=self._latest_eligibility(manifest),
            publication=self._publication(manifest),
            package=self._latest_package(manifest),
            projection=self._latest_projection(manifest),
        )

    def _latest_economic(
        self,
        manifest: RunManifest,
    ) -> StoredLifecycleRecord[EconomicValidationRecord]:
        record = self._latest_economic_optional(manifest)
        if record is None:
            raise FileNotFoundError("No existe validación económica para la corrida.")
        return record

    def _latest_economic_optional(
        self,
        manifest: RunManifest,
    ) -> StoredLifecycleRecord[EconomicValidationRecord] | None:
        latest = self.repository.latest(
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            kind="economic_validations",
            model_type=EconomicValidationRecord,
        )
        if latest is None:
            return None
        path, record = latest
        return StoredLifecycleRecord(record, path, sha256_file(path), reused=True)

    def _latest_performance(
        self,
        manifest: RunManifest,
    ) -> StoredLifecycleRecord[PerformanceAssessmentRecord] | None:
        latest = self.repository.latest(
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            kind="performance_assessments",
            model_type=PerformanceAssessmentRecord,
        )
        if latest is None:
            return None
        path, record = latest
        return StoredLifecycleRecord(record, path, sha256_file(path), reused=True)

    def _latest_eligibility(
        self,
        manifest: RunManifest,
    ) -> StoredLifecycleRecord[PublicationEligibilityDecision] | None:
        latest = self.repository.latest(
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            kind="publication_eligibility",
            model_type=PublicationEligibilityDecision,
        )
        if latest is None:
            return None
        path, record = latest
        return StoredLifecycleRecord(record, path, sha256_file(path), reused=True)

    def _latest_package(
        self,
        manifest: RunManifest,
    ) -> StoredLifecycleRecord[PackageRecord] | None:
        latest = self.repository.latest(
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            kind="packages",
            model_type=PackageRecord,
        )
        if latest is None:
            return None
        path, record = latest
        return StoredLifecycleRecord(record, path, sha256_file(path), reused=True)

    def _latest_projection(
        self,
        manifest: RunManifest,
    ) -> StoredLifecycleRecord[RunManifestV2] | None:
        latest = self.repository.latest(
            contract_id=manifest.contract_id,
            period=manifest.period,
            run_id=manifest.run_id,
            kind="run_manifests_v2",
            model_type=RunManifestV2,
        )
        if latest is None:
            return None
        path, record = latest
        return StoredLifecycleRecord(record, path, sha256_file(path), reused=True)

    def _publication(self, manifest: RunManifest) -> PublicationRecord | None:
        path = (
            self.run_repository.publication_root
            / manifest.contract_id
            / manifest.period
            / manifest.run_id
            / "publication_manifest.json"
        )
        if not path.is_file():
            return None
        return PublicationRecord.model_validate_json(path.read_bytes())


__all__ = [
    "LifecycleService",
    "LifecycleState",
    "StoredLifecycleRecord",
]
