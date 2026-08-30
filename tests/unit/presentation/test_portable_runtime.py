"""Pruebas del bootstrap y diagnóstico del ejecutable portable."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from licitacion_2025_02.infrastructure.workspace import WorkspaceLayout
from licitacion_2025_02.presentation.gui import portable

pytestmark = pytest.mark.unit


def test_resolve_portable_root_respects_explicit_environment_and_executable(tmp_path: Path) -> None:
    explicit = tmp_path / "explicit"
    configured = tmp_path / "configured"
    executable = tmp_path / "portable" / "MA-DVC.exe"

    assert portable.resolve_portable_root(explicit) == explicit.resolve()
    assert (
        portable.resolve_portable_root(environment={portable.PORTABLE_ROOT_ENV: str(configured)})
        == configured.resolve()
    )
    assert (
        portable.resolve_portable_root(environment={}, executable=executable, platform="win32")
        == executable.parent.resolve()
    )
    assert (
        portable.resolve_portable_root(
            environment={}, executable=tmp_path / "python.exe", cwd=tmp_path, platform="win32"
        )
        == tmp_path.resolve()
    )


def test_portable_health_check_validates_resources_and_external_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "portable"
    root.mkdir()
    (root / "pyproject.toml").write_text("[project]\nname='x'\nversion='1'\n", encoding="utf-8")
    (root / "src").mkdir()
    (root / portable.PORTABLE_MARKER).write_text("{}\n", encoding="utf-8")
    for relative in portable._REQUIRED_RUNTIME_PATHS:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"fixture")

    workspace = WorkspaceLayout.from_root(tmp_path / "workspace")
    monkeypatch.setattr(portable, "health_check", lambda _root: {"status": "PASS"})
    monkeypatch.setattr(
        portable,
        "load_project_configuration",
        lambda _root: SimpleNamespace(contract=SimpleNamespace(contract_id="licitacion_2025_02")),
    )
    monkeypatch.setattr(portable, "resolve_workspace", lambda environment: workspace)

    report = portable.portable_health_check(root)

    assert report["status"] == "PASS"
    assert report["mode"] == "portable"
    assert report["workspace"]["root"] == str(workspace.root)
    assert report["requires_external_python"] is False
    assert report["requires_powershell"] is False
    assert report["requires_administrator"] is False


def test_portable_main_writes_machine_readable_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "portable"
    report_path = tmp_path / "evidence" / "health.json"
    expected = {"status": "PASS", "portable_root": str(root)}
    monkeypatch.setattr(portable, "portable_health_check", lambda _root: expected)

    exit_code = portable.main(["--root", str(root), "--portable-check", str(report_path)])

    assert exit_code == 0
    assert json.loads(report_path.read_text(encoding="utf-8")) == expected
    assert json.loads(capsys.readouterr().out) == expected


def test_portable_main_accepts_environment_health_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    root = tmp_path / "portable"
    report_path = tmp_path / "evidence" / "environment-health.json"
    expected = {"status": "PASS", "portable_root": str(root)}
    monkeypatch.setenv(portable.PORTABLE_CHECK_ENV, str(report_path))
    monkeypatch.setattr(portable, "portable_health_check", lambda _root: expected)

    exit_code = portable.main(["--root", str(root)])

    assert exit_code == 0
    assert json.loads(report_path.read_text(encoding="utf-8")) == expected
    assert json.loads(capsys.readouterr().out) == expected


def test_worker_script_executes_inside_portable_runtime(tmp_path: Path) -> None:
    output = tmp_path / "worker.json"
    script = tmp_path / "worker.py"
    script.write_text(
        "import json, pathlib, sys\n"
        "pathlib.Path(sys.argv[1]).write_text(json.dumps(sys.argv[2:]), encoding='utf-8')\n",
        encoding="utf-8",
    )

    exit_code = portable.main([str(script), str(output), "áéíóú", "argumento con espacios"])

    assert exit_code == 0
    assert json.loads(output.read_text(encoding="utf-8")) == [
        "áéíóú",
        "argumento con espacios",
    ]


def test_worker_script_propagates_system_exit(tmp_path: Path) -> None:
    script = tmp_path / "worker.py"
    script.write_text("raise SystemExit(7)\n", encoding="utf-8")

    assert portable.run_worker_script(script, []) == 7
