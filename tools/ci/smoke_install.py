"""Instala el wheel construido en un entorno limpio y verifica CLI/import multiplataforma."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path


def select_single_wheel(dist_dir: Path) -> Path:
    """Selecciona un único wheel y rechaza artefactos ambiguos."""

    wheels = sorted(dist_dir.glob("*.whl"))
    if len(wheels) != 1:
        raise ValueError(
            f"Se esperaba exactamente un wheel en {dist_dir}; encontrados={len(wheels)}."
        )
    return wheels[0].resolve()


def venv_executables(venv_dir: Path, *, windows: bool) -> tuple[Path, Path, Path]:
    """Obtiene Python y los entrypoints CLI/GUI instalados."""

    if windows:
        scripts = venv_dir / "Scripts"
        return scripts / "python.exe", scripts / "ma-dvc.exe", scripts / "ma-dvc-gui.exe"
    binaries = venv_dir / "bin"
    return binaries / "python", binaries / "ma-dvc", binaries / "ma-dvc-gui"


def _run(command: list[str], *, cwd: Path) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(  # noqa: S603
        command,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"Comando falló con código {completed.returncode}: {command!r}\n"
            f"STDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}"
        )
    return completed


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run_smoke_install(
    *,
    repo_root: Path,
    dist_dir: Path,
    venv_dir: Path,
    evidence_dir: Path,
    python_version: str,
) -> dict[str, object]:
    """Crea el entorno limpio, instala el wheel y conserva evidencia."""

    uv_executable = shutil.which("uv")
    if uv_executable is None:
        raise RuntimeError("No se encontró el ejecutable uv en PATH.")

    wheel = select_single_wheel(dist_dir)
    if venv_dir.exists():
        shutil.rmtree(venv_dir)
    evidence_dir.mkdir(parents=True, exist_ok=True)

    _run(
        [uv_executable, "venv", str(venv_dir), "--python", python_version],
        cwd=repo_root,
    )
    python_executable, cli_executable, gui_executable = venv_executables(
        venv_dir,
        windows=sys.platform == "win32",
    )
    _run(
        [
            uv_executable,
            "pip",
            "install",
            "--python",
            str(python_executable),
            str(wheel),
        ],
        cwd=repo_root,
    )

    version = _run([str(cli_executable), "version", "--json"], cwd=repo_root)
    help_result = _run([str(cli_executable), "--help"], cwd=repo_root)
    imported = _run(
        [
            str(python_executable),
            "-c",
            "import licitacion_2025_02; print(licitacion_2025_02.__version__)",
        ],
        cwd=repo_root,
    )
    gui_check = _run(
        [str(gui_executable), "--check", "--root", str(repo_root)],
        cwd=repo_root,
    )

    version_payload = json.loads(version.stdout)
    if not isinstance(version_payload, dict):
        raise RuntimeError("ma-dvc version --json no entregó un objeto JSON.")
    gui_payload = json.loads(gui_check.stdout)
    if not isinstance(gui_payload, dict):
        raise RuntimeError("ma-dvc-gui --check no entregó un objeto JSON.")
    if gui_payload.get("status") != "PASS":
        raise RuntimeError(
            "ma-dvc-gui --check reportó FAIL desde el wheel instalado: "
            + json.dumps(gui_payload, ensure_ascii=False)
        )

    (evidence_dir / "version.json").write_text(
        json.dumps(version_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (evidence_dir / "help.txt").write_text(
        help_result.stdout,
        encoding="utf-8",
        newline="\n",
    )
    (evidence_dir / "gui_check.json").write_text(
        json.dumps(gui_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    report: dict[str, object] = {
        "schema_version": "1.0.0",
        "status": "PASS",
        "platform": sys.platform,
        "python_version_requested": python_version,
        "wheel": wheel.name,
        "wheel_sha256": _sha256(wheel),
        "package_version": imported.stdout.strip(),
        "cli_version": version_payload,
        "gui_check": gui_payload,
    }
    (evidence_dir / "smoke_install.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist-dir", type=Path, default=Path("dist"))
    parser.add_argument("--venv-dir", type=Path, default=Path("_ci/smoke-venv"))
    parser.add_argument("--evidence-dir", type=Path, default=Path("_ci/smoke-install"))
    parser.add_argument("--python-version", default="3.12")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    repo_root = Path.cwd().resolve()
    report = run_smoke_install(
        repo_root=repo_root,
        dist_dir=args.dist_dir.resolve(),
        venv_dir=args.venv_dir.resolve(),
        evidence_dir=args.evidence_dir.resolve(),
        python_version=args.python_version,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
