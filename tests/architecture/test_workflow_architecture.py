"""Invariantes arquitectónicas del orquestador mensual."""

from __future__ import annotations

from pathlib import Path

from licitacion_2025_02.application.monthly_workflow import MonthlyWorkflowBuilder
from licitacion_2025_02.application.project_configuration import load_project_configuration

ROOT = Path(__file__).resolve().parents[2]


def test_monthly_workflow_does_not_invoke_legacy_modules() -> None:
    project = load_project_configuration(ROOT)
    definitions = MonthlyWorkflowBuilder(project, "2026-06").definitions()

    commands = [
        argument
        for definition in definitions
        for command in definition.commands
        for argument in command.argv
    ]

    assert not [value for value in commands if "legacy" in value.lower()]
    assert not [value for value in commands if value.endswith("_1h.py")]


def test_contract_declares_all_workflow_configurations() -> None:
    project = load_project_configuration(ROOT)
    mapping = project.contract.workflow.as_mapping()

    assert set(mapping) == {
        "calculation_methodology",
        "cmg_extract",
        "dvc_extract_withdrawals",
        "dvc_transform_withdrawals",
        "dvc_purchase_point",
        "dvc_report",
    }
    assert all((ROOT / value).is_file() for value in mapping.values())
