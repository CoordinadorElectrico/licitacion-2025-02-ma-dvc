"""Pruebas del diagnóstico previo de corridas inmutables."""

from __future__ import annotations

import platform
from pathlib import Path
from types import SimpleNamespace
from typing import cast

from pytest import MonkeyPatch

from licitacion_2025_02.application import doctor as doctor_module
from licitacion_2025_02.application.doctor import run_doctor
from licitacion_2025_02.application.project_configuration import ProjectConfiguration
from licitacion_2025_02.domain.runs import GitMetadata
from licitacion_2025_02.infrastructure.runtime_encoding import RuntimeEncodingReport

_DIGEST = "a" * 64


def _project(tmp_path: Path) -> ProjectConfiguration:
    performance = tmp_path / "config" / "performance" / "budgets.toml"
    performance.parent.mkdir(parents=True)
    performance.write_text(
        """
schema_version = "1.0.0"
budget_id = "test"
description = "test"
enforcement = "publish"
rules = []

[comparative_acceptance]
formal_phase = 12
same_machine_required = true
same_inputs_required = true
cold_and_warm_runs_required = true
repetitions_per_mode = 3
core_workflow_duration_ratio_max = 1.0
immutable_total_duration_ratio_max = 1.0
critical_stage_regression_allowed = false
final_uat_phase = 15
""".lstrip(),
        encoding="utf-8",
        newline="\n",
    )
    return cast(
        ProjectConfiguration,
        SimpleNamespace(
            repo_root=tmp_path,
            contract=SimpleNamespace(contract_id="licitacion_2025_02"),
        ),
    )


class _FakeBuilder:
    def __init__(self, project: ProjectConfiguration, period: object) -> None:
        del period
        required = project.repo_root / "input.csv"
        self.paths = SimpleNamespace(external_inputs=(required,))


def _encoding_report() -> RuntimeEncodingReport:
    return RuntimeEncodingReport(
        utf8_mode=1,
        stdin_encoding="utf-8",
        stdin_errors="strict",
        stdout_encoding="utf-8",
        stdout_errors="strict",
        stderr_encoding="utf-8",
        stderr_errors="strict",
        console_input_code_page=65001,
        console_output_code_page=65001,
    )


def _clean_git() -> GitMetadata:
    return GitMetadata(
        available=True,
        commit="b" * 40,
        short_commit="b" * 12,
        branch="feat/040-runs-inmutables",
        dirty=False,
        status_sha256=_DIGEST,
        diff_sha256=_DIGEST,
    )


def test_doctor_passes_with_clean_environment(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    project = _project(tmp_path)
    (tmp_path / "input.csv").write_text("x\n", encoding="utf-8", newline="\n")
    monkeypatch.setattr(doctor_module, "MonthlyWorkflowBuilder", _FakeBuilder)
    monkeypatch.setattr(doctor_module, "collect_git_metadata", lambda _root: _clean_git())
    monkeypatch.setattr(doctor_module, "runtime_encoding_report", _encoding_report)
    monkeypatch.setattr(platform, "python_version", lambda: "3.12.3")
    monkeypatch.setattr(
        platform,
        "python_version_tuple",
        lambda: ("3", "12", "3"),
    )

    # El objetivo de este test es validar el doctor en un entorno limpio.
    # pytest usa en Windows rutas temporales deliberadamente largas, por lo que
    # el presupuesto MAX_PATH debe aislarse aquí; su integración FAIL se cubre
    # en test_doctor_fails_before_run_when_path_budget_is_unsafe.
    monkeypatch.setattr(
        doctor_module,
        "assess_windows_path_budget",
        lambda **_kwargs: SimpleNamespace(
            safe=True,
            detail="Presupuesto de rutas seguro para test.",
            to_dict=lambda: {"safe": True},
        ),
    )

    workspace_root = tmp_path.parent / f"{tmp_path.name}-workspace"
    report = run_doctor(project, "2026-06", runs_root=workspace_root, minimum_free_gib=0)

    assert report.status == "PASS"
    assert report.passed
    assert {check.check_id for check in report.checks} >= {
        "runtime.python",
        "runtime.encoding",
        "workspace.location",
        "source.git",
        "inputs.required",
        "filesystem.free_space",
        "filesystem.hardlink",
        "performance.budget",
        "filesystem.path_length",
        "filesystem.write",
    }


def test_doctor_fails_when_required_input_is_missing(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    project = _project(tmp_path)
    monkeypatch.setattr(doctor_module, "MonthlyWorkflowBuilder", _FakeBuilder)
    monkeypatch.setattr(doctor_module, "collect_git_metadata", lambda _root: _clean_git())
    monkeypatch.setattr(doctor_module, "runtime_encoding_report", _encoding_report)
    monkeypatch.setattr(platform, "python_version", lambda: "3.12.3")
    monkeypatch.setattr(
        platform,
        "python_version_tuple",
        lambda: ("3", "12", "3"),
    )

    report = run_doctor(project, "202606", runs_root=tmp_path / "runs", minimum_free_gib=0)

    assert report.status == "FAIL"
    check = next(item for item in report.checks if item.check_id == "inputs.required")
    assert check.status == "FAIL"
    assert check.details == {"missing": [(tmp_path / "input.csv").as_posix()]}


def test_doctor_fails_before_run_when_path_budget_is_unsafe(
    tmp_path: Path,
    monkeypatch: MonkeyPatch,
) -> None:
    project = _project(tmp_path)
    (tmp_path / "input.csv").write_text("x\n", encoding="utf-8", newline="\n")
    monkeypatch.setattr(doctor_module, "MonthlyWorkflowBuilder", _FakeBuilder)
    monkeypatch.setattr(doctor_module, "collect_git_metadata", lambda _root: _clean_git())
    monkeypatch.setattr(doctor_module, "runtime_encoding_report", _encoding_report)
    monkeypatch.setattr(platform, "python_version", lambda: "3.12.3")
    monkeypatch.setattr(platform, "python_version_tuple", lambda: ("3", "12", "3"))

    long_workspace = tmp_path.parent / (f"{tmp_path.name}-" + "workspace-largo-" * 4)
    report = run_doctor(
        project,
        "202607",
        runs_root=long_workspace / "runs",
        package_root=long_workspace / "packages" / "official",
        minimum_free_gib=0,
    )

    check = next(item for item in report.checks if item.check_id == "filesystem.path_length")
    assert check.status == "FAIL"
    assert check.details is not None
    assert check.details["safe"] is False
    assert report.status == "FAIL"
