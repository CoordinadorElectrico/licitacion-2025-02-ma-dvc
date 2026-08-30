"""Ejecuta el artefacto Windows portable sin Python, uv, Git ni PowerShell externos."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from .portable_common import is_windows_runtime, load_portable_config, sha256_file, write_json
from .verify_portable import verify_portable_archive


def _extract_root(archive_path: Path, destination: Path) -> Path:
    with zipfile.ZipFile(archive_path) as archive:
        names = archive.namelist()
        roots = {PurePosixPath(name).parts[0] for name in names if PurePosixPath(name).parts}
        if len(roots) != 1:
            raise ValueError(f"ZIP no tiene una única raíz: {sorted(roots)}.")
        archive.extractall(destination)
    return destination / next(iter(roots))


def run_portable_smoke(
    *,
    repo_root: Path,
    archive_path: Path,
    output_dir: Path,
    keep: bool = False,
) -> dict[str, Any]:
    if not is_windows_runtime():
        raise RuntimeError("El smoke del ejecutable portable solo se ejecuta en Windows.")
    config = load_portable_config(repo_root / "config/distribution/windows_portable.toml")
    structural = verify_portable_archive(archive_path, config)

    parent = output_dir.resolve()
    if parent.exists():
        shutil.rmtree(parent)
    accent_root = parent / config.smoke.accent_path
    accent_root.mkdir(parents=True)
    portable_root = _extract_root(archive_path.resolve(), accent_root)
    evidence = parent / "evidence"
    report_path = evidence / "portable_check.json"
    workspace = parent / "workspace externo áéíóú"

    env = os.environ.copy()
    for name in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT"):
        env.pop(name, None)
    env.update(
        {
            "MA_DVC_PORTABLE_ROOT": str(portable_root),
            "MA_DVC_PORTABLE_CHECK": str(report_path),
            "MA_DVC_WORKSPACE": str(workspace),
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
        }
    )
    executable = portable_root / f"{config.artifact_name}.exe"
    completed = subprocess.run(  # noqa: S603
        [str(executable)],
        cwd=portable_root,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        timeout=config.smoke.timeout_seconds,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"Smoke portable falló con código {completed.returncode}.\n"
            f"STDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}"
        )
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or payload.get("status") != "PASS":
        raise RuntimeError(f"El ejecutable reportó un health check inválido: {payload!r}.")
    requirements = (
        "requires_external_python",
        "requires_git",
        "requires_uv",
        "requires_powershell",
        "requires_administrator",
    )
    if any(payload.get(name) is not False for name in requirements):
        raise RuntimeError(f"El health check no acredita autonomía portable: {payload!r}.")
    if not workspace.is_dir() or workspace.is_relative_to(portable_root):
        raise RuntimeError("El workspace portable no fue creado externamente.")

    report: dict[str, Any] = {
        "schema_version": "1.0.0",
        "status": "PASS",
        "archive": str(archive_path.resolve()),
        "archive_sha256": sha256_file(archive_path.resolve()),
        "portable_root": str(portable_root),
        "workspace": str(workspace),
        "path_with_spaces_and_accents": True,
        "external_python_required": False,
        "external_uv_required": False,
        "external_git_required": False,
        "powershell_required": False,
        "administrator_required": False,
        "health_check": payload,
        "structural_verification": structural,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }
    write_json(evidence / "portable_smoke.json", report)
    if not keep:
        shutil.rmtree(accent_root)
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("_ci/windows-portable-smoke"))
    parser.add_argument("--keep", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    report = run_portable_smoke(
        repo_root=args.repo_root.resolve(),
        archive_path=args.archive.resolve(),
        output_dir=args.output_dir.resolve(),
        keep=args.keep,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
