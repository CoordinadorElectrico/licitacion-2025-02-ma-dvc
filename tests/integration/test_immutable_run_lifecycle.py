"""Ciclo integrado: snapshot, workflow simulado, seal y verificación."""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import pytest
from pytest import MonkeyPatch

from licitacion_2025_02.application import run_service as service_module
from licitacion_2025_02.application.monthly_orchestrator import (
    MonthlyOrchestrator,
    WorkflowRunReport,
)
from licitacion_2025_02.application.monthly_workflow import MonthlyWorkflowBuilder
from licitacion_2025_02.application.project_configuration import load_project_configuration
from licitacion_2025_02.application.run_service import ImmutableRunService
from licitacion_2025_02.domain.runs import GitMetadata, RunStatus, RuntimeMetadata
from licitacion_2025_02.domain.validation import (
    ValidationCategory,
    ValidationCheck,
    ValidationDecision,
    ValidationReport,
    ValidationStatus,
    summarize_checks,
)
from licitacion_2025_02.domain.workflow import (
    EXIT_SUCCESS,
    ExecutionStatus,
    StageExecution,
)
from licitacion_2025_02.infrastructure.validation_report_io import write_validation_report

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]
_DIGEST = "a" * 64


@pytest.fixture
def short_repo_root() -> Iterator[Path]:
    """Usa una raíz temporal corta para no depender de MAX_PATH en Windows."""

    with TemporaryDirectory(prefix="m9-") as directory:
        yield Path(directory) / "r"


def _copy_project(destination: Path) -> None:
    destination.mkdir()
    for directory in ("config", "inputs", "templates", "src"):
        shutil.copytree(ROOT / directory, destination / directory)
    for filename in (
        "pyproject.toml",
        "requirements.txt",
        "MANIFEST.in",
        ".python-version",
    ):
        shutil.copy2(ROOT / filename, destination / filename)


def _write_output(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".json":
        path.write_text("{}\n", encoding="utf-8", newline="\n")
    else:
        path.write_text("test\n", encoding="utf-8", newline="\n")


def test_full_immutable_run_becomes_validated_and_verifiable(
    short_repo_root: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    repo_root = short_repo_root
    _copy_project(repo_root)
    project = load_project_configuration(repo_root)
    source_builder = MonthlyWorkflowBuilder(project, "2026-06")
    for path in source_builder.paths.external_inputs:
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("placeholder\n", encoding="utf-8", newline="\n")

    git = GitMetadata(
        available=True,
        commit="b" * 40,
        short_commit="b" * 12,
        branch="feat/040-runs-inmutables",
        dirty=False,
        status_sha256=_DIGEST,
        diff_sha256=_DIGEST,
    )
    runtime = RuntimeMetadata(
        operator="alvaro",
        hostname="host",
        platform="Windows",
        python_version="3.12.3",
        python_implementation="CPython",
        python_executable="python.exe",
        dependency_fingerprint=_DIGEST,
        dependency_count=2,
    )
    monkeypatch.setattr(service_module, "collect_git_metadata", lambda _root: git)
    monkeypatch.setattr(
        service_module,
        "collect_runtime_metadata",
        lambda: (runtime, ("pydantic==2", "typer==0.27")),
    )

    def fake_run(
        self: MonthlyOrchestrator,
        **kwargs: Any,
    ) -> WorkflowRunReport:
        orchestrator = self
        selected = orchestrator.select(kwargs.get("from_stage"), kwargs.get("to_stage"))
        paths = orchestrator.builder.paths
        for definition in selected:
            for output in definition.outputs:
                _write_output(output)
        paths.assigned_withdrawals_manifest.write_text(
            json.dumps(
                {
                    "methodology": {"execution_engine": "streaming_positional_v2"},
                    "performance": {
                        "rows_per_second": 120_000.0,
                        "elapsed_seconds": 24.0,
                        "batch_rows": 8_192,
                        "io_buffer_bytes": 8 * 1024**2,
                    },
                }
            ),
            encoding="utf-8",
            newline="\n",
        )
        paths.purchase_energy_manifest.write_text(
            json.dumps(
                {
                    "methodology": {"routing_engine": "compiled_linear_routes_v1"},
                    "metrics": {
                        "filas_por_segundo_z2": 55_000.0,
                        "filas_por_segundo_z3": 54_000.0,
                    },
                }
            ),
            encoding="utf-8",
            newline="\n",
        )
        paths.dvc_summary.write_text(
            json.dumps(
                {
                    "methodology": {
                        "performance": {"valuation_engine": "compiled_modulation_decimal_v1"}
                    }
                }
            ),
            encoding="utf-8",
            newline="\n",
        )
        stages = tuple(
            StageExecution(
                stage=definition.stage,
                title=definition.title,
                status=ExecutionStatus.SUCCESS,
                started_at_utc="2026-08-07T12:00:00+00:00",
                finished_at_utc="2026-08-07T12:00:01+00:00",
                duration_seconds=10.0 if definition.stage.value == "dvc" else 1.0,
                return_code=0,
                message="OK",
                outputs=tuple(path.as_posix() for path in definition.outputs),
            )
            for definition in selected
        )
        context = orchestrator.run_context
        assert context is not None
        return WorkflowRunReport(
            run_id=context.run_id,
            contract_id=orchestrator.project.contract.contract_id,
            period=orchestrator.period.yyyymm,
            status="SUCCESS",
            exit_code=EXIT_SUCCESS,
            started_at_utc=context.started_at_utc,
            finished_at_utc="2026-08-07T12:02:00+00:00",
            duration_seconds=100.0,
            dry_run=False,
            resume=False,
            force=bool(kwargs.get("force")),
            stages=stages,
        )

    monkeypatch.setattr(MonthlyOrchestrator, "run", fake_run)

    def fake_formal_validation(*args: Any, **kwargs: Any) -> ValidationReport:
        run_id = str(kwargs["run_id"])
        output_dir = Path(kwargs["output_dir"])
        portable_root = Path(kwargs["portable_root"])
        check = ValidationCheck(
            check_id="integration.formal",
            category=ValidationCategory.RUN_INTEGRITY,
            status=ValidationStatus.PASS,
            title="Validación formal simulada",
            message="PASS",
        )
        report = ValidationReport(
            report_id=f"validation-202606-{run_id}",
            contract_id="licitacion_2025_02",
            tender_id="licitacion_2025_02",
            period="202606",
            run_id=run_id,
            generated_at_utc="2026-08-07T12:02:01+00:00",
            status=ValidationStatus.PASS,
            policy_id="test",
            policy_sha256=_DIGEST,
            artifact_set_sha256=_DIGEST,
            duration_seconds=1.0,
            rows_scanned=1,
            rows_per_second=1.0,
            checks=(check,),
            summary=summarize_checks([check]),
            decision=ValidationDecision(
                preseal_eligible=True,
                formal_status_accepted=True,
                performance_gate_passed=True,
                clean_run=True,
                postseal_verification_status="PENDING",
                publishable=False,
            ),
            performance_gate={"status": "PASS"},
        )
        return write_validation_report(
            report,
            output_dir,
            portable_root=portable_root,
        )

    monkeypatch.setattr(service_module, "run_formal_validation", fake_formal_validation)

    result = ImmutableRunService(
        project,
        "2026-06",
        runs_root=repo_root / "runs",
        capture_output=True,
    ).execute()

    assert result.manifest.status is RunStatus.COMPLETED
    assert result.manifest.publishable is False
    assert result.manifest.complete
    assert result.manifest.source_set_sha256 != "0" * 64
    assert result.verification.passed
    assert (result.run_dir / "run_manifest.json").is_file()
    assert (result.run_dir / "run_manifest.sha256").is_file()
    assert not (result.run_dir / ".running.lock").exists()
    lifecycle_root = repo_root / "runs" / "_lifecycle"
    assert not lifecycle_root.exists()
