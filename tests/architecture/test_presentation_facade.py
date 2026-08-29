"""Invariantes de separación entre aplicación, CLI y futura GUI Flet."""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "licitacion_2025_02"


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            modules.add(node.module)
    return modules


@pytest.mark.architecture
def test_shared_application_contract_is_presentation_neutral() -> None:
    for relative in (
        "application/app_facade.py",
        "application/events.py",
        "application/view_models.py",
    ):
        path = SRC / relative
        text = path.read_text(encoding="utf-8")
        imports = _imports(path)
        assert "typer" not in imports
        assert not any(module.startswith("rich") for module in imports)
        assert not any(module.startswith("flet") for module in imports)
        assert "subprocess" not in imports
        assert "ma-dvc" not in text.casefold() or relative == "application/app_facade.py"


@pytest.mark.architecture
def test_cli_presentation_depends_on_application_contract_not_domain_services() -> None:
    renderer_imports = _imports(SRC / "presentation" / "cli" / "renderers.py")
    event_imports = _imports(SRC / "presentation" / "cli" / "events.py")
    assert renderer_imports == {
        "__future__",
        "collections.abc",
        "rich.console",
        "rich.table",
        "application.view_models",
    }
    assert event_imports == {
        "__future__",
        "rich.console",
        "application.events",
    }


@pytest.mark.architecture
def test_primary_cli_flows_use_app_facade_without_self_subprocess() -> None:
    source = (SRC / "cli.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    facade_commands = {
        "contracts_list_command",
        "contracts_show_command",
        "plan_command",
        "run_command",
        "run_range_command",
        "performance_assess_command",
        "finalize_run_command",
        "finalize_range_command",
        "doctor_command",
        "runs_list_command",
        "runs_show_command",
        "runs_use_command",
        "runs_open_command",
        "workspace_show_command",
        "config_check_command",
    }
    functions = {
        node.name: ast.get_source_segment(source, node) or ""
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
    }
    assert facade_commands <= functions.keys()
    for command in facade_commands:
        assert "AppFacade" in functions[command]
        assert "subprocess" not in functions[command]
    for forbidden in (
        "MonthlyOrchestrator(",
        "ImmutableRunService(",
        "RangeExecutionService(",
        "RunCatalogService(",
        "FinalizationService(",
        "run_doctor(",
    ):
        assert forbidden not in source


@pytest.mark.architecture
def test_flet_gui_dependency_is_pinned_and_entrypoint_is_declared() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    dependencies = {str(item) for item in project["project"]["dependencies"]}
    scripts = project["project"].get("scripts", {})

    assert "flet[cli,desktop]==0.86.5" in dependencies
    assert "ma-dvc-gui" in scripts
    assert "presentation.gui.app" in str(scripts["ma-dvc-gui"])
    gui = SRC / "presentation" / "gui"
    assert gui.is_dir()
    for filename in ("app.py", "controller.py", "shell.py", "views.py"):
        assert (gui / filename).is_file()
