"""Construye y empaqueta la aplicación Flet como ZIP Windows portable verificable."""

from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from .portable_common import (
    PortableConfig,
    copy_runtime_resources,
    copy_vc_runtime,
    deterministic_zip,
    git_text,
    is_windows_runtime,
    load_portable_config,
    locked_versions,
    project_metadata,
    remove_tree,
    run_checked,
    sha256_file,
    utc_now,
    validate_forbidden_paths,
    write_checksums,
    write_json,
)
from .sbom import generate_sbom
from .verify_portable import verify_portable_archive, verify_portable_root


def _quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _dependency_lines(repo_root: Path, config: PortableConfig) -> tuple[str, ...]:
    versions = locked_versions(repo_root / "uv.lock")
    required = ("flet", "lxml", "openpyxl", "pydantic", "rich", "typer")
    missing = [name for name in required if name not in versions]
    if missing:
        raise ValueError(f"uv.lock no contiene dependencias requeridas: {missing}.")
    if versions["flet"] != config.flet_version:
        raise ValueError(
            f"Flet en lock ({versions['flet']}) difiere de política ({config.flet_version})."
        )
    return tuple(f"{name}=={versions[name]}" for name in required)


def _write_staging_project(
    repo_root: Path,
    staging_root: Path,
    config: PortableConfig,
    *,
    version: str,
    build_number: int,
) -> None:
    src = staging_root / "src"
    src.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        repo_root / "src/licitacion_2025_02",
        src / "licitacion_2025_02",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo"),
    )
    shutil.copy2(repo_root / "src/portable_main.py", src / "main.py")
    assets = src / "assets"
    assets.mkdir()
    shutil.copy2(repo_root / "assets/windows/icon_windows.png", assets / "icon_windows.png")
    dependencies = ",\n    ".join(_quote(item) for item in _dependency_lines(repo_root, config))
    pyproject = f"""[project]
name = "ma-dvc-portable"
version = {_quote(version)}
requires-python = "=={config.python_version}.*"
dependencies = [
    {dependencies},
]

[tool.flet]
product = {_quote(config.product_name)}
company = {_quote(config.company_name)}
copyright = {_quote(config.copyright)}
build_number = {build_number}
build_version = {_quote(version)}

[tool.flet.app]
path = "src"
module = "main.py"

[tool.flet.windows]
artifact = {_quote(config.artifact_name)}

[tool.flet.compile]
app = true
packages = true

[tool.flet.cleanup]
app = true
packages = true

[tool.flet.boot_screen]
name = "flet"

[tool.flet.boot_screen.flet]
theme_mode = "auto"
bgcolor_light = "#F4F8FB"
bgcolor_dark = "#0D1B2A"
spinner_color_light = "#006D77"
spinner_color_dark = "#70D6D1"
spinner_size = 32
text_color_light = "#18324A"
text_color_dark = "#F2F7FA"
"""
    (staging_root / "pyproject.toml").write_text(
        pyproject,
        encoding="utf-8",
        newline="\n",
    )
    (staging_root / "README.md").write_text(
        "# MA/DVC Windows portable\n",
        encoding="utf-8",
        newline="\n",
    )


def _verify_flet_cli(repo_root: Path, config: PortableConfig) -> tuple[Path, str]:
    executable = shutil.which("flet")
    if executable is None:
        raise RuntimeError("No se encontró flet en PATH; ejecute uv sync --locked --extra dev.")
    completed = run_checked([executable, "--version"], cwd=repo_root)
    output = completed.stdout.strip()
    if config.flet_version not in output or config.flutter_version not in output:
        raise RuntimeError(
            "Versiones Flet/Flutter inesperadas. "
            f"Esperadas={config.flet_version}/{config.flutter_version}; observadas={output!r}."
        )
    return Path(executable).resolve(), output


def _locate_bundle_root(raw_output: Path, artifact_name: str) -> Path:
    executable_name = f"{artifact_name}.exe"
    candidates = tuple(raw_output.rglob(executable_name))
    if len(candidates) != 1:
        raise FileNotFoundError(
            f"Se esperaba un único {executable_name} bajo {raw_output}; "
            f"encontrados={[str(path) for path in candidates]}."
        )
    root = candidates[0].parent
    if not (root / "data").is_dir():
        raise FileNotFoundError(f"El bundle Windows no contiene data/: {root}.")
    return root


def _root_pyproject(name: str, version: str) -> str:
    return (
        "[project]\n"
        f"name = {_quote(name)}\n"
        f"version = {_quote(version)}\n"
        'requires-python = ">=3.12,<3.13"\n'
    )


def _operation_readme(config: PortableConfig, version: str) -> str:
    return f"""{config.product_name} {version} · Windows x64 portable

INICIO
1. Descomprima la carpeta completa en una ubicación escribible.
2. Ejecute {config.artifact_name}.exe con doble clic.
3. No mueva solamente el EXE: mantenga juntas las DLL y la carpeta data.

REQUISITOS DEL OPERADOR
- Windows 10/11 x64.
- No requiere Python, uv, Git, PowerShell ni privilegios administrativos.
- Los datos mensuales se seleccionan desde ubicaciones externas; no vienen incluidos.
- El workspace se crea por defecto en %LOCALAPPDATA%\\CoordinadorElectrico\\ma-dvc.

INTEGRIDAD
- Verifique el SHA-256 externo del ZIP antes de descomprimir.
- CHECKSUMS.sha256 cubre todos los archivos internos de esta carpeta.
- PROVENANCE.json, VERSION.json y SBOM.spdx.json conservan versión y procedencia.

SOPORTE
Use la pantalla Diagnóstico de la aplicación y conserve la evidencia JSON ante incidentes.
"""


def _write_runtime_metadata(
    repo_root: Path,
    portable_root: Path,
    config: PortableConfig,
    *,
    project_name: str,
    version: str,
    build_number: int,
    flet_cli_output: str,
    copied_vc_runtime: tuple[str, ...],
) -> None:
    commit = git_text(repo_root, "rev-parse", "HEAD")
    status = git_text(repo_root, "status", "--porcelain=v1", "--untracked-files=all")
    if status:
        raise RuntimeError("No se puede generar una distribución desde un working tree sucio.")
    describe = git_text(repo_root, "describe", "--always", "--dirty", "--tags")
    origin = git_text(repo_root, "remote", "get-url", "origin", required=False)
    created = utc_now()
    marker = {
        "schema_version": "1.0.0",
        "distribution_id": config.distribution_id,
        "product": config.product_name,
        "version": version,
        "platform": "windows",
        "architecture": config.architecture,
        "entrypoint": f"{config.artifact_name}.exe",
    }
    version_payload = {
        "schema_version": "1.0.0",
        "application": project_name,
        "product": config.product_name,
        "version": version,
        "build_number": build_number,
        "commit": commit,
        "flet_version": config.flet_version,
        "flutter_version": config.flutter_version,
        "python_version": config.python_version,
        "architecture": config.architecture,
    }
    provenance = {
        "schema_version": "1.0.0",
        "distribution_id": config.distribution_id,
        "created_at_utc": created,
        "commit": commit,
        "git_describe": describe,
        "origin": origin,
        "dirty": False,
        "builder_platform": sys.platform,
        "builder_python": sys.version.split()[0],
        "flet_cli": flet_cli_output,
        "vc_runtime_app_local": list(copied_vc_runtime),
        "github": {
            "repository": os.environ.get("GITHUB_REPOSITORY"),
            "run_id": os.environ.get("GITHUB_RUN_ID"),
            "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
            "sha": os.environ.get("GITHUB_SHA"),
        },
    }
    write_json(portable_root / config.portable_marker, marker)
    write_json(portable_root / "VERSION.json", version_payload)
    write_json(portable_root / "PROVENANCE.json", provenance)
    (portable_root / "README_OPERACION.txt").write_text(
        _operation_readme(config, version),
        encoding="utf-8",
        newline="\r\n",
    )
    (portable_root / "pyproject.toml").write_text(
        _root_pyproject(project_name, version), encoding="utf-8", newline="\n"
    )
    src_marker = portable_root / "src/.portable-root"
    src_marker.parent.mkdir(parents=True)
    src_marker.write_text("portable\n", encoding="utf-8", newline="\n")
    for name in ("NOTICE.md", "AUTHORS.md"):
        shutil.copy2(repo_root / name, portable_root / name)


def _find_signtool() -> Path | None:
    direct = shutil.which("signtool")
    if direct:
        return Path(direct).resolve()
    kits = (
        Path(os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)")) / "Windows Kits/10/bin"
    )
    candidates = sorted(kits.glob("*/x64/signtool.exe"), reverse=True)
    return candidates[0].resolve() if candidates else None


def _sign_executable(
    portable_root: Path,
    config: PortableConfig,
    *,
    require_signing: bool,
) -> dict[str, Any]:
    pfx_base64 = os.environ.get(config.signing.pfx_base64_env, "").strip()
    password = os.environ.get(config.signing.pfx_password_env, "")
    if not pfx_base64 or not password:
        if require_signing:
            raise RuntimeError(
                "La firma fue requerida pero las credenciales PFX no están configuradas."
            )
        return {
            "schema_version": "1.0.0",
            "status": "NOT_CONFIGURED",
            "policy": config.signing.policy,
            "timestamp_url": config.signing.timestamp_url,
        }
    tool = _find_signtool()
    if tool is None:
        raise RuntimeError("No se encontró signtool.exe para firmar la distribución.")
    executable = portable_root / f"{config.artifact_name}.exe"
    with tempfile.TemporaryDirectory(prefix="ma-dvc-sign-") as temporary:
        pfx = Path(temporary) / "certificate.pfx"
        pfx.write_bytes(base64.b64decode(pfx_base64, validate=True))
        run_checked(
            [
                str(tool),
                "sign",
                "/fd",
                "SHA256",
                "/td",
                "SHA256",
                "/tr",
                config.signing.timestamp_url,
                "/f",
                str(pfx),
                "/p",
                password,
                str(executable),
            ],
            cwd=portable_root,
        )
        verification = run_checked(
            [str(tool), "verify", "/pa", "/v", str(executable)], cwd=portable_root
        )
    return {
        "schema_version": "1.0.0",
        "status": "SIGNED",
        "tool": str(tool),
        "timestamp_url": config.signing.timestamp_url,
        "verification": verification.stdout,
    }


def _find_defender() -> Path | None:
    candidates = [
        Path(os.environ.get("PROGRAMFILES", r"C:\Program Files")) / "Windows Defender/MpCmdRun.exe",
    ]
    platform = (
        Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
        / "Microsoft/Windows Defender/Platform"
    )
    candidates.extend(sorted(platform.glob("*/MpCmdRun.exe"), reverse=True))
    return next((path.resolve() for path in candidates if path.is_file()), None)


def _scan_defender(
    portable_root: Path,
    config: PortableConfig,
    *,
    require_antivirus: bool,
) -> dict[str, Any]:
    tool = _find_defender() if sys.platform == "win32" else None
    if tool is None:
        if require_antivirus:
            raise RuntimeError("No se encontró Microsoft Defender MpCmdRun.exe.")
        return {
            "schema_version": "1.0.0",
            "status": "NOT_AVAILABLE",
            "provider": config.antivirus_provider,
        }
    completed = subprocess.run(  # noqa: S603
        [str(tool), "-Scan", "-ScanType", "3", "-File", str(portable_root), "-DisableRemediation"],
        cwd=portable_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="backslashreplace",
        check=False,
    )
    status = "PASS" if completed.returncode == 0 else "FAIL"
    if require_antivirus and status != "PASS":
        raise RuntimeError(
            f"Microsoft Defender reportó código {completed.returncode}.\n"
            f"STDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}"
        )
    return {
        "schema_version": "1.0.0",
        "status": status,
        "provider": config.antivirus_provider,
        "tool": str(tool),
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }


def build_windows_portable(
    *,
    repo_root: Path,
    work_root: Path,
    output_root: Path,
    clean: bool,
    require_signing: bool,
    require_antivirus: bool,
) -> dict[str, Any]:
    if not is_windows_runtime():
        raise RuntimeError("flet build windows debe ejecutarse en Windows.")
    config = load_portable_config(repo_root / "config/distribution/windows_portable.toml")
    project_name, version = project_metadata(repo_root)
    build_number_text = git_text(repo_root, "rev-list", "--count", "HEAD")
    if build_number_text is None:
        raise RuntimeError("Git no entrego el numero de build para HEAD.")
    build_number = int(build_number_text)
    flet_executable, flet_cli_output = _verify_flet_cli(repo_root, config)

    if clean:
        remove_tree(work_root)
        remove_tree(output_root)
    staging = work_root / "app"
    raw_output = work_root / "flet-windows"
    staging.mkdir(parents=True, exist_ok=True)
    _write_staging_project(
        repo_root,
        staging,
        config,
        version=version,
        build_number=build_number,
    )
    environment = {
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
        "FLET_CLI_NO_RICH_OUTPUT": "1",
    }
    build = run_checked(
        [
            str(flet_executable),
            "build",
            "windows",
            "--output",
            str(raw_output),
            "--python-version",
            config.python_version,
            "--project",
            "ma_dvc",
            "--artifact",
            config.artifact_name,
            "--product",
            config.product_name,
            "--company",
            config.company_name,
            "--copyright",
            config.copyright,
            "--build-number",
            str(build_number),
            "--build-version",
            version,
            "--compile-app",
            "--compile-packages",
            "--cleanup-app",
            "--cleanup-packages",
            "--yes",
            "--no-rich-output",
        ],
        cwd=staging,
        environment=environment,
    )
    bundle_root = _locate_bundle_root(raw_output, config.artifact_name)
    distribution_name = config.output_name(version)
    portable_root = output_root / distribution_name
    remove_tree(portable_root)
    shutil.copytree(bundle_root, portable_root)
    copied_vc_runtime = copy_vc_runtime(portable_root, config.runtime.vc_runtime_dlls)
    copy_runtime_resources(repo_root, portable_root, config)
    _write_runtime_metadata(
        repo_root,
        portable_root,
        config,
        project_name=project_name,
        version=version,
        build_number=build_number,
        flet_cli_output=flet_cli_output,
        copied_vc_runtime=copied_vc_runtime,
    )
    generate_sbom(repo_root, portable_root / "SBOM.spdx.json")
    signing = _sign_executable(portable_root, config, require_signing=require_signing)
    write_json(portable_root / "SIGNING.json", signing)
    antivirus = _scan_defender(portable_root, config, require_antivirus=require_antivirus)
    write_json(portable_root / "ANTIVIRUS.json", antivirus)
    validate_forbidden_paths(portable_root, config)
    write_checksums(portable_root, portable_root / "CHECKSUMS.sha256")
    structural = verify_portable_root(
        portable_root,
        config,
        require_signed=require_signing,
        require_antivirus=require_antivirus,
    )

    archive = output_root / f"{distribution_name}.zip"
    deterministic_zip(portable_root, archive, distribution_name)
    sidecar = Path(str(archive) + ".sha256.txt")
    archive_sha = sha256_file(archive)
    sidecar.write_text(f"{archive_sha}  {archive.name}\n", encoding="utf-8", newline="\n")
    archive_report = verify_portable_archive(
        archive,
        config,
        require_signed=require_signing,
        require_antivirus=require_antivirus,
    )
    evidence = output_root / "evidence"
    write_json(
        evidence / "build.json",
        {
            "schema_version": "1.0.0",
            "status": "PASS",
            "command": build.args,
            "stdout": build.stdout,
            "stderr": build.stderr,
            "portable": structural,
            "archive": archive_report,
        },
    )
    return {
        "schema_version": "1.0.0",
        "status": "PASS",
        "version": version,
        "commit": git_text(repo_root, "rev-parse", "HEAD"),
        "portable_root": str(portable_root),
        "archive": str(archive),
        "archive_sha256": archive_sha,
        "sidecar": str(sidecar),
        "signing": signing["status"],
        "antivirus": antivirus["status"],
        "structural_verification": structural,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--work-root", type=Path, default=Path("_build/windows-portable"))
    parser.add_argument("--output-root", type=Path, default=Path("_dist/windows-portable"))
    parser.add_argument("--clean", action="store_true")
    parser.add_argument("--require-signing", action="store_true")
    parser.add_argument("--require-antivirus", action="store_true")
    return parser


def main() -> int:
    args = build_parser().parse_args()
    report = build_windows_portable(
        repo_root=args.repo_root.resolve(),
        work_root=args.work_root.resolve(),
        output_root=args.output_root.resolve(),
        clean=args.clean,
        require_signing=args.require_signing,
        require_antivirus=args.require_antivirus,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
