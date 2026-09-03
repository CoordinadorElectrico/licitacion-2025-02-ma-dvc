"""Bootstrap y diagnóstico del ejecutable Windows portable."""

from __future__ import annotations

import argparse
import json
import os
import runpy
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from ...application.project_configuration import load_project_configuration
from ...infrastructure.operational_root import prepare_operational_root
from ...infrastructure.workspace import (
    WORKSPACE_ENV,
    assert_workspace_separated,
    resolve_workspace,
)
from .app import _run_flet, health_check

PORTABLE_ROOT_ENV = "MA_DVC_PORTABLE_ROOT"
PORTABLE_CHECK_ENV = "MA_DVC_PORTABLE_CHECK"
PORTABLE_MARKER = "MA-DVC.portable.json"
_REQUIRED_RUNTIME_PATHS = (
    "config/contracts/licitacion_2025_02.toml",
    "config/tenders/licitacion_2025_02.toml",
    "config/calendar/exceptions.toml",
    "config/references/cpi.toml",
    "config/references/modulation.toml",
    "config/validation/default.toml",
    "templates/ma/MA_Licitacion2025_02_template.xlsx",
    "inputs/reference/cpi/cpi_cne.csv",
    "inputs/reference/modulation/modulacion_energia__ds_20t_2025.csv",
    "inputs/master/dvc/dimensiones_contractuales_licitacion_2025_02.csv",
)


def resolve_portable_root(
    explicit: Path | None = None,
    *,
    environment: Mapping[str, str] | None = None,
    executable: Path | None = None,
    cwd: Path | None = None,
    platform: str | None = None,
) -> Path:
    """Resuelve la carpeta externa que acompaña al ejecutable portable."""

    if explicit is not None:
        return explicit.expanduser().resolve()
    env = os.environ if environment is None else environment
    configured = env.get(PORTABLE_ROOT_ENV, "").strip()
    if configured:
        return Path(os.path.expandvars(configured)).expanduser().resolve()

    current_platform = sys.platform if platform is None else platform
    candidate = Path(sys.executable) if executable is None else executable
    executable_name = candidate.name.casefold()
    python_names = {"python.exe", "pythonw.exe", "python3.exe", "python", "python3"}
    if current_platform == "win32" and executable_name not in python_names:
        return candidate.expanduser().resolve().parent
    return (cwd or Path.cwd()).expanduser().resolve()


def portable_health_check(root: Path) -> dict[str, Any]:
    """Valida que el runtime autocontenido pueda operar sin entorno de desarrollo."""

    portable_root = root.expanduser().resolve()
    gui_report = dict(health_check(portable_root))
    resources = {
        relative: (portable_root / relative).is_file() for relative in _REQUIRED_RUNTIME_PATHS
    }
    marker = portable_root / PORTABLE_MARKER
    source_mode = not marker.is_file()
    root_markers = {
        "pyproject.toml": (portable_root / "pyproject.toml").is_file(),
        "src": (portable_root / "src").is_dir(),
        PORTABLE_MARKER: marker.is_file() or source_mode,
    }

    workspace_status = "PASS"
    workspace_error: str | None = None
    workspace_root = ""
    operational_root = portable_root
    try:
        workspace = resolve_workspace(environment=dict(os.environ)).prepare()
        assert_workspace_separated(portable_root, workspace)
        workspace_root = str(workspace.root)
        operational_root = prepare_operational_root(portable_root, workspace_root=workspace.root)
    except Exception as exc:
        workspace_status = "FAIL"
        workspace_error = str(exc)

    configuration_status = "PASS"
    configuration_error: str | None = None
    try:
        load_project_configuration(operational_root)
    except Exception as exc:  # el reporte debe conservar el diagnóstico completo
        configuration_status = "FAIL"
        configuration_error = str(exc)

    checks_pass = (
        gui_report.get("status") == "PASS"
        and all(resources.values())
        and all(root_markers.values())
        and configuration_status == "PASS"
        and workspace_status == "PASS"
    )
    return {
        "schema_version": "1.0.0",
        "status": "PASS" if checks_pass else "FAIL",
        "mode": "source" if source_mode else "portable",
        "portable_root": str(portable_root),
        "operational_root": str(operational_root),
        "executable": sys.executable,
        "python_runtime": sys.version.split()[0],
        "gui": gui_report,
        "resources": resources,
        "root_markers": root_markers,
        "configuration": {
            "status": configuration_status,
            "error": configuration_error,
        },
        "workspace": {
            "status": workspace_status,
            "root": workspace_root,
            "environment_variable": WORKSPACE_ENV,
            "error": workspace_error,
        },
        "requires_external_python": False,
        "requires_git": False,
        "requires_uv": False,
        "requires_powershell": False,
        "requires_administrator": False,
    }


def _write_report(path: Path, report: Mapping[str, Any]) -> None:
    destination = path.expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(dict(report), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def run_worker_script(script: Path, arguments: list[str]) -> int:
    """Ejecuta un step Python dentro del runtime embebido del EXE portable."""

    resolved = script.expanduser().resolve()
    if not resolved.is_file() or resolved.suffix.casefold() != ".py":
        raise FileNotFoundError(f"No existe el script worker portable: {resolved}")
    previous_argv = sys.argv[:]
    try:
        sys.argv = [str(resolved), *arguments]
        runpy.run_path(str(resolved), run_name="__main__")
    except SystemExit as exc:
        if exc.code is None:
            return 0
        if isinstance(exc.code, int):
            return exc.code
        print(str(exc.code), file=sys.stderr)
        return 1
    finally:
        sys.argv = previous_argv
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MA/DVC Windows portable")
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument(
        "--portable-check",
        type=Path,
        default=None,
        metavar="JSON",
        help="Valida el runtime sin abrir ventana y escribe evidencia JSON.",
    )
    parser.add_argument("--web", action="store_true", help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    args, unknown = build_parser().parse_known_args(argv)
    if unknown and Path(unknown[0]).suffix.casefold() == ".py":
        return run_worker_script(Path(unknown[0]), unknown[1:])
    root = resolve_portable_root(args.root)
    environment_check = os.environ.get(PORTABLE_CHECK_ENV, "").strip()
    report_path = args.portable_check or (Path(environment_check) if environment_check else None)
    if report_path is not None:
        report = portable_health_check(root)
        _write_report(report_path, report)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "PASS" else 1
    operational_root = prepare_operational_root(root)
    _run_flet(operational_root, web=args.web)
    return 0


__all__ = [
    "PORTABLE_CHECK_ENV",
    "PORTABLE_MARKER",
    "PORTABLE_ROOT_ENV",
    "build_parser",
    "main",
    "portable_health_check",
    "resolve_portable_root",
    "run_worker_script",
]
