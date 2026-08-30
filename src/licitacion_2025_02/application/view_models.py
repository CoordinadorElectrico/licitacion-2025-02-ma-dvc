"""Modelos de vista inmutables compartidos por presentaciones CLI y GUI."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from enum import StrEnum
from typing import Any, Literal, cast

_ACTIONABLE_CODE = re.compile(r"^\[(?P<code>[A-Z0-9_-]+)\]\s*(?P<message>.*)$")


class ViewModel:
    """Contrato serializable común de los modelos de presentación."""

    def to_dict(self) -> dict[str, Any]:
        return cast(dict[str, Any], _json_ready(asdict(cast(Any, self))))


def _json_ready(value: Any) -> Any:
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, dict):
        return {key: _json_ready(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_ready(item) for item in value]
    return value


class ViewTone(StrEnum):
    NEUTRAL = "neutral"
    INFO = "info"
    SUCCESS = "success"
    WARNING = "warning"
    ERROR = "error"


class ScreenId(StrEnum):
    HOME = "home"
    INPUTS = "inputs"
    EXECUTE = "execute"
    RUNS = "runs"
    RESULTS = "results"
    PUBLICATIONS = "publications"
    DIAGNOSTICS = "diagnostics"
    SETTINGS = "settings"
    ABOUT = "about"


@dataclass(frozen=True, slots=True)
class NavigationDestinationViewModel(ViewModel):
    screen: ScreenId
    route: str
    label: str
    icon: str
    section: Literal["primary", "secondary"]


@dataclass(frozen=True, slots=True)
class NavigationViewModel(ViewModel):
    primary: tuple[NavigationDestinationViewModel, ...]
    secondary: tuple[NavigationDestinationViewModel, ...]

    @classmethod
    def product_default(cls) -> NavigationViewModel:
        return cls(
            primary=(
                NavigationDestinationViewModel(ScreenId.HOME, "/", "Inicio", "home", "primary"),
                NavigationDestinationViewModel(
                    ScreenId.INPUTS,
                    "/inputs",
                    "Insumos",
                    "drive_folder_upload",
                    "primary",
                ),
                NavigationDestinationViewModel(
                    ScreenId.EXECUTE,
                    "/execute",
                    "Nueva ejecución",
                    "play_circle",
                    "primary",
                ),
                NavigationDestinationViewModel(
                    ScreenId.RUNS, "/runs", "Corridas", "history", "primary"
                ),
                NavigationDestinationViewModel(
                    ScreenId.RESULTS,
                    "/results",
                    "Resultados",
                    "analytics",
                    "primary",
                ),
                NavigationDestinationViewModel(
                    ScreenId.PUBLICATIONS,
                    "/publications",
                    "Publicaciones",
                    "inventory_2",
                    "primary",
                ),
            ),
            secondary=(
                NavigationDestinationViewModel(
                    ScreenId.DIAGNOSTICS,
                    "/diagnostics",
                    "Diagnóstico",
                    "health_and_safety",
                    "secondary",
                ),
                NavigationDestinationViewModel(
                    ScreenId.SETTINGS,
                    "/settings",
                    "Configuración",
                    "settings",
                    "secondary",
                ),
                NavigationDestinationViewModel(
                    ScreenId.ABOUT,
                    "/about",
                    "Acerca de",
                    "info",
                    "secondary",
                ),
            ),
        )


@dataclass(frozen=True, slots=True)
class IncidentViewModel(ViewModel):
    code: str
    title: str
    message: str
    observed: str | None
    expected: str | None
    action: str | None
    tone: ViewTone = ViewTone.ERROR

    @classmethod
    def from_exception(cls, exc: BaseException) -> IncidentViewModel:
        lines = [line.strip() for line in str(exc).splitlines() if line.strip()]
        first = lines[0] if lines else type(exc).__name__
        match = _ACTIONABLE_CODE.match(first)
        code = match.group("code") if match else type(exc).__name__.upper()
        message = match.group("message") if match else first
        fields: dict[str, str] = {}
        for line in lines[1:]:
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            fields[key.strip().casefold()] = value.strip()
        return cls(
            code=code,
            title="Operación no completada",
            message=message,
            observed=fields.get("observado"),
            expected=fields.get("esperado"),
            action=fields.get("acción") or fields.get("accion"),
        )


@dataclass(frozen=True, slots=True)
class ContractSummaryViewModel(ViewModel):
    contract_id: str
    name: str
    status: str
    supply_start: str
    supply_end: str
    path: str


@dataclass(frozen=True, slots=True)
class OfferPointViewModel(ViewModel):
    zone: str
    bar: str
    tension_kv: int


@dataclass(frozen=True, slots=True)
class ContractDetailViewModel(ViewModel):
    contract_id: str
    name: str
    status: str
    supply_start: str
    supply_end: str
    path: str
    price_base_usd_mwh: str
    pmme_usd_mwh: str
    offer_points: tuple[OfferPointViewModel, ...]
    workflow: dict[str, str]


@dataclass(frozen=True, slots=True)
class PreflightCheckViewModel(ViewModel):
    check_id: str
    status: str
    message: str
    details: dict[str, Any] | None


@dataclass(frozen=True, slots=True)
class WorkflowStagePlanViewModel(ViewModel):
    stage: str
    title: str
    status: str
    reason: str
    missing_inputs: tuple[str, ...]
    existing_outputs: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WorkflowPlanViewModel(ViewModel):
    contract_id: str
    period: str
    from_stage: str
    to_stage: str
    status: str
    passed: bool
    preflight_status: str
    preflight_checks: tuple[PreflightCheckViewModel, ...]
    stages: tuple[WorkflowStagePlanViewModel, ...]

    def cli_payload(self) -> dict[str, Any]:
        return {
            "contract_id": self.contract_id,
            "period": self.period,
            "from_stage": self.from_stage,
            "to_stage": self.to_stage,
            "status": self.status,
            "preflight": {
                "contract_id": self.contract_id,
                "period": self.period,
                "status": self.preflight_status,
                "checks": [check.to_dict() for check in self.preflight_checks],
            },
            "stages": [stage.to_dict() for stage in self.stages],
        }


@dataclass(frozen=True, slots=True)
class WorkflowStageResultViewModel(ViewModel):
    stage: str
    status: str
    duration_seconds: float
    message: str


@dataclass(frozen=True, slots=True)
class WorkflowRunViewModel(ViewModel):
    run_id: str
    contract_id: str
    period: str
    status: str
    exit_code: int
    started_at_utc: str
    finished_at_utc: str
    duration_seconds: float
    dry_run: bool
    resume: bool
    force: bool
    stages: tuple[WorkflowStageResultViewModel, ...]
    error: str | None

    @property
    def succeeded(self) -> bool:
        return self.exit_code == 0

    def cli_payload(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0.0",
            "run_id": self.run_id,
            "contract_id": self.contract_id,
            "period": self.period,
            "status": self.status,
            "exit_code": self.exit_code,
            "started_at_utc": self.started_at_utc,
            "finished_at_utc": self.finished_at_utc,
            "duration_seconds": self.duration_seconds,
            "dry_run": self.dry_run,
            "resume": self.resume,
            "force": self.force,
            "stages": [stage.to_dict() for stage in self.stages],
            "error": self.error,
        }


@dataclass(frozen=True, slots=True)
class RunExecutionViewModel(ViewModel):
    mode: Literal["TRANSIENT", "IMMUTABLE"]
    workflow: WorkflowRunViewModel
    plan: WorkflowPlanViewModel | None
    run_dir: str | None
    manifest: dict[str, Any] | None
    verification: dict[str, Any] | None
    verification_status: str | None
    calculation_status: str
    next_action: str

    @property
    def passed(self) -> bool:
        return self.workflow.succeeded and self.verification_status in {None, "PASS"}

    @property
    def exit_code(self) -> int:
        if self.workflow.succeeded and self.verification_status not in {None, "PASS"}:
            return 3
        return self.workflow.exit_code

    def cli_payload(self) -> dict[str, Any]:
        if self.mode == "TRANSIENT":
            return self.workflow.cli_payload()
        if self.run_dir is None or self.manifest is None or self.verification is None:
            raise ValueError("Una corrida IMMUTABLE requiere directorio, manifest y verificación.")
        return {
            "run_dir": self.run_dir,
            "manifest": self.manifest,
            "workflow": self.workflow.cli_payload(),
            "verification": self.verification,
        }


@dataclass(frozen=True, slots=True)
class RangeExecutionViewModel(ViewModel):
    status: str
    batch_id: str
    contract_id: str
    start_period: str
    end_period: str
    manifest_path: str
    completed_periods: tuple[str, ...]
    failed_periods: tuple[str, ...]
    pending_periods: tuple[str, ...]
    next_action: str

    @property
    def passed(self) -> bool:
        return self.status == "COMPLETED"


@dataclass(frozen=True, slots=True)
class RunArtifactsViewModel(ViewModel):
    run_dir: str
    manifest: str
    technical_report: str | None
    dvc_summary: str | None
    cne_summary: str | None
    publication_dir: str | None
    package: str | None


@dataclass(frozen=True, slots=True)
class RunCatalogEntryViewModel(ViewModel):
    period: str
    finished_at_local: str
    run_id: str
    short_run_id: str
    application_version: str
    git_commit: str | None
    calculation_status: str
    economic_status: str | None
    performance_status: str | None
    eligibility_status: str | None
    publicable: bool
    published: bool
    package_status: str | None
    dvc_total_usd: str | None
    duration_seconds: float
    next_action: str
    aliases: tuple[str, ...]
    artifacts: RunArtifactsViewModel


@dataclass(frozen=True, slots=True)
class AliasIndexViewModel(ViewModel):
    contract_id: str
    period: str
    updated_at_utc: str
    latest: str | None
    current: str | None
    published: str | None


@dataclass(frozen=True, slots=True)
class ArtifactLocationViewModel(ViewModel):
    artifact: str
    path: str


@dataclass(frozen=True, slots=True)
class FinalizationStepViewModel(ViewModel):
    step: str
    status: str
    detail: str


@dataclass(frozen=True, slots=True)
class FinalizeRunViewModel(ViewModel):
    status: str
    contract_id: str
    period: str
    run_id: str
    steps: tuple[FinalizationStepViewModel, ...]
    publication_path: str | None
    package_path: str | None
    package_sha256: str | None
    lifecycle_manifest_path: str | None
    blockers: tuple[str, ...]
    next_action: str

    @property
    def passed(self) -> bool:
        return self.status == "PASS"


@dataclass(frozen=True, slots=True)
class FinalizeRangeViewModel(ViewModel):
    status: str
    contract_id: str
    start_period: str
    end_period: str
    batch_id: str | None
    results: tuple[FinalizeRunViewModel, ...]
    range_package_path: str | None
    range_package_sha256: str | None
    range_package_reused: bool

    @property
    def passed(self) -> bool:
        return self.status == "PASS"


@dataclass(frozen=True, slots=True)
class PerformanceCheckViewModel(ViewModel):
    rule_id: str
    status: str
    metric_path: str
    observed: float | None
    threshold: float
    operator: str
    unit: str


@dataclass(frozen=True, slots=True)
class PerformanceAssessmentViewModel(ViewModel):
    status: str
    record: dict[str, Any]
    assessment_id: str
    contract_id: str
    period: str
    run_id: str
    budget_id: str
    reason: str
    generated_at_utc: str
    checks: tuple[PerformanceCheckViewModel, ...]
    record_path: str
    sha256: str
    reused: bool

    @property
    def passed(self) -> bool:
        return self.status == "PASS"

    def cli_payload(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "record": self.record,
            "path": self.record_path,
            "sha256": self.sha256,
        }


@dataclass(frozen=True, slots=True)
class ConfigurationCheckViewModel(ViewModel):
    check_id: str
    status: str
    message: str
    details: dict[str, Any] | None


@dataclass(frozen=True, slots=True)
class ConfigurationViewModel(ViewModel):
    status: str
    contract_id: str
    contract_path: str
    checks: tuple[ConfigurationCheckViewModel, ...]
    summary: dict[str, Any]

    @property
    def passed(self) -> bool:
        return self.status != "FAIL"


@dataclass(frozen=True, slots=True)
class InputRequirementViewModel(ViewModel):
    key: str
    label: str
    destination: str
    path: str
    extensions: tuple[str, ...]
    category: str
    required: bool
    exists: bool
    size_bytes: int | None
    sha256: str | None


@dataclass(frozen=True, slots=True)
class InputInventoryViewModel(ViewModel):
    status: str
    period: str
    root: str
    items: tuple[InputRequirementViewModel, ...]
    missing: tuple[str, ...]
    ready: bool
    next_action: str


@dataclass(frozen=True, slots=True)
class InputImportViewModel(ViewModel):
    status: str
    period: str
    key: str
    source: str
    destination: str
    mode: str
    size_bytes: int
    sha256: str
    inventory: InputInventoryViewModel


@dataclass(frozen=True, slots=True)
class ApplicationShellViewModel(ViewModel):
    application: str
    title: str
    version: str
    package_version: str
    navigation: NavigationViewModel


@dataclass(frozen=True, slots=True)
class DoctorCheckViewModel(ViewModel):
    check_id: str
    status: str
    message: str
    details: dict[str, object] | None


@dataclass(frozen=True, slots=True)
class DoctorViewModel(ViewModel):
    status: str
    contract_id: str
    period: str
    checks: tuple[DoctorCheckViewModel, ...]

    @property
    def passed(self) -> bool:
        return self.status != "FAIL"


@dataclass(frozen=True, slots=True)
class WorkspaceViewModel(ViewModel):
    root: str
    runs: str
    packages: str
    logs: str
    exports: str
    environment_variable: str
    prepared: bool


__all__ = [
    "AliasIndexViewModel",
    "ApplicationShellViewModel",
    "ArtifactLocationViewModel",
    "ConfigurationCheckViewModel",
    "ConfigurationViewModel",
    "ContractDetailViewModel",
    "ContractSummaryViewModel",
    "DoctorCheckViewModel",
    "DoctorViewModel",
    "FinalizationStepViewModel",
    "FinalizeRangeViewModel",
    "FinalizeRunViewModel",
    "IncidentViewModel",
    "InputImportViewModel",
    "InputInventoryViewModel",
    "InputRequirementViewModel",
    "NavigationDestinationViewModel",
    "NavigationViewModel",
    "OfferPointViewModel",
    "PerformanceAssessmentViewModel",
    "PerformanceCheckViewModel",
    "PreflightCheckViewModel",
    "RangeExecutionViewModel",
    "RunArtifactsViewModel",
    "RunCatalogEntryViewModel",
    "RunExecutionViewModel",
    "ScreenId",
    "ViewModel",
    "ViewTone",
    "WorkflowPlanViewModel",
    "WorkflowRunViewModel",
    "WorkflowStagePlanViewModel",
    "WorkflowStageResultViewModel",
    "WorkspaceViewModel",
]
