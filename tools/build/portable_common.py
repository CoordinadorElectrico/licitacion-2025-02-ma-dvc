"""Primitivas seguras y reproducibles para la distribución Windows portable."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tomllib
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

_CHUNK = 1024 * 1024
_ZIP_EPOCH = (1980, 1, 1, 0, 0, 0)


@dataclass(frozen=True, slots=True)
class RuntimePolicy:
    required_files: tuple[str, ...]
    resource_directories: tuple[str, ...]
    forbidden_prefixes: tuple[str, ...]
    vc_runtime_dlls: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SigningPolicy:
    policy: str
    timestamp_url: str
    pfx_base64_env: str
    pfx_password_env: str


@dataclass(frozen=True, slots=True)
class SmokePolicy:
    timeout_seconds: int
    accent_path: str


@dataclass(frozen=True, slots=True)
class PortableConfig:
    schema_version: str
    distribution_id: str
    product_name: str
    artifact_name: str
    company_name: str
    copyright: str
    architecture: str
    python_version: str
    flet_version: str
    flutter_version: str
    portable_marker: str
    output_name_template: str
    runtime: RuntimePolicy
    signing: SigningPolicy
    antivirus_provider: str
    antivirus_required_for_release: bool
    smoke: SmokePolicy

    def output_name(self, version: str) -> str:
        return self.output_name_template.format(version=version)


def _strings(value: object, *, name: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{name} debe ser una lista de strings.")
    return tuple(value)


def load_portable_config(path: Path) -> PortableConfig:
    """Carga la política versionada de distribución Windows."""

    with path.open("rb") as file:
        raw = tomllib.load(file)
    runtime = raw.get("runtime")
    signing = raw.get("signing")
    antivirus = raw.get("antivirus")
    smoke = raw.get("smoke")
    if not isinstance(runtime, dict):
        raise ValueError("La configuración portable no contiene todas las secciones requeridas.")
    if not isinstance(signing, dict):
        raise ValueError("La configuración portable no contiene todas las secciones requeridas.")
    if not isinstance(antivirus, dict):
        raise ValueError("La configuración portable no contiene todas las secciones requeridas.")
    if not isinstance(smoke, dict):
        raise ValueError("La configuración portable no contiene todas las secciones requeridas.")
    runtime_data = dict(runtime)
    signing_data = dict(signing)
    antivirus_data = dict(antivirus)
    smoke_data = dict(smoke)
    return PortableConfig(
        schema_version=str(raw["schema_version"]),
        distribution_id=str(raw["distribution_id"]),
        product_name=str(raw["product_name"]),
        artifact_name=str(raw["artifact_name"]),
        company_name=str(raw["company_name"]),
        copyright=str(raw["copyright"]),
        architecture=str(raw["architecture"]),
        python_version=str(raw["python_version"]),
        flet_version=str(raw["flet_version"]),
        flutter_version=str(raw["flutter_version"]),
        portable_marker=str(raw["portable_marker"]),
        output_name_template=str(raw["output_name_template"]),
        runtime=RuntimePolicy(
            required_files=_strings(runtime_data["required_files"], name="runtime.required_files"),
            resource_directories=_strings(
                runtime_data["resource_directories"], name="runtime.resource_directories"
            ),
            forbidden_prefixes=_strings(
                runtime_data["forbidden_prefixes"], name="runtime.forbidden_prefixes"
            ),
            vc_runtime_dlls=_strings(
                runtime_data["vc_runtime_dlls"], name="runtime.vc_runtime_dlls"
            ),
        ),
        signing=SigningPolicy(
            policy=str(signing_data["policy"]),
            timestamp_url=str(signing_data["timestamp_url"]),
            pfx_base64_env=str(signing_data["pfx_base64_env"]),
            pfx_password_env=str(signing_data["pfx_password_env"]),
        ),
        antivirus_provider=str(antivirus_data["provider"]),
        antivirus_required_for_release=bool(antivirus_data["required_for_release"]),
        smoke=SmokePolicy(
            timeout_seconds=int(smoke_data["timeout_seconds"]),
            accent_path=str(smoke_data["accent_path"]),
        ),
    )


def project_metadata(repo_root: Path) -> tuple[str, str]:
    with (repo_root / "pyproject.toml").open("rb") as file:
        project = tomllib.load(file)["project"]
    return str(project["name"]), str(project["version"])


def locked_versions(lock_path: Path) -> dict[str, str]:
    with lock_path.open("rb") as file:
        lock = tomllib.load(file)
    versions: dict[str, str] = {}
    packages = lock.get("package", [])
    if not isinstance(packages, list):
        raise ValueError("uv.lock no contiene una lista package válida.")
    for item in packages:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            versions[str(item["name"])] = str(item["version"])
    return versions


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for block in iter(lambda: file.read(_CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def git_text(repo_root: Path, *args: str, required: bool = True) -> str | None:
    executable = shutil.which("git")
    if executable is None:
        if required:
            raise RuntimeError("No se encontró git en PATH.")
        return None
    completed = subprocess.run(  # noqa: S603
        [executable, *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        check=False,
    )
    if completed.returncode == 0:
        return completed.stdout.strip()
    if required:
        raise RuntimeError(completed.stderr.strip() or f"git {' '.join(args)} falló")
    return None


def run_checked(
    command: list[str],
    *,
    cwd: Path,
    environment: dict[str, str] | None = None,
    timeout: int | None = None,
) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    if environment:
        env.update(environment)
    completed = subprocess.run(  # noqa: S603
        command,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="strict",
        timeout=timeout,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"Comando falló con código {completed.returncode}: {command!r}\n"
            f"STDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}"
        )
    return completed


def safe_relative(value: str) -> PurePosixPath:
    path = PurePosixPath(value.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"Ruta relativa insegura: {value!r}.")
    return path


def copy_runtime_resources(repo_root: Path, destination: Path, config: PortableConfig) -> None:
    """Copia solo recursos versionados necesarios; nunca insumos mensuales u outputs."""

    for relative in config.runtime.resource_directories:
        safe = safe_relative(relative)
        source = repo_root.joinpath(*safe.parts)
        if source.is_dir():
            shutil.copytree(source, destination.joinpath(*safe.parts), dirs_exist_ok=True)
    for relative in config.runtime.required_files:
        safe = safe_relative(relative)
        source = repo_root.joinpath(*safe.parts)
        if not source.is_file():
            raise FileNotFoundError(f"Recurso runtime requerido faltante: {source}.")
        target = destination.joinpath(*safe.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def iter_files(root: Path) -> tuple[Path, ...]:
    return tuple(
        sorted((path for path in root.rglob("*") if path.is_file()), key=lambda p: p.as_posix())
    )


def validate_forbidden_paths(root: Path, config: PortableConfig) -> None:
    bad: list[str] = []
    for path in iter_files(root):
        relative = path.relative_to(root).as_posix()
        if any(
            relative.casefold().startswith(prefix.casefold())
            for prefix in config.runtime.forbidden_prefixes
        ):
            bad.append(relative)
    if bad:
        raise ValueError(f"La distribución contiene rutas prohibidas: {bad}.")


def write_checksums(root: Path, destination: Path) -> tuple[dict[str, str], ...]:
    records: list[dict[str, str]] = []
    lines: list[str] = []
    for path in iter_files(root):
        if path.resolve() == destination.resolve():
            continue
        relative = path.relative_to(root).as_posix()
        digest = sha256_file(path)
        records.append({"path": relative, "sha256": digest})
        lines.append(f"{digest}  {relative}")
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return tuple(records)


def deterministic_zip(source_root: Path, destination: Path, archive_root: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    safe_archive = safe_relative(archive_root)
    with zipfile.ZipFile(
        destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for path in iter_files(source_root):
            relative = path.relative_to(source_root).as_posix()
            arcname = str(safe_archive / PurePosixPath(relative))
            info = zipfile.ZipInfo(arcname, _ZIP_EPOCH)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(
                info, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=9
            )


def is_windows_runtime() -> bool:
    """Indica en runtime si el proceso se ejecuta en Windows."""

    return sys.platform == "win32"


def copy_vc_runtime(portable_root: Path, names: tuple[str, ...]) -> tuple[str, ...]:
    """Incluye el runtime MSVC app-local cuando Windows lo expone en System32."""

    if not is_windows_runtime():
        return ()
    system_root = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
    copied: list[str] = []
    missing: list[str] = []
    for name in names:
        destination = portable_root / name
        if destination.is_file():
            continue
        source = system_root / "System32" / name
        if source.is_file():
            shutil.copy2(source, destination)
            copied.append(name)
        else:
            missing.append(name)
    if missing:
        raise FileNotFoundError(
            "No se encontraron DLL del runtime VC++ requeridas para distribución app-local: "
            + ", ".join(missing)
        )
    return tuple(copied)


def remove_tree(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)


__all__ = [
    "PortableConfig",
    "RuntimePolicy",
    "SigningPolicy",
    "SmokePolicy",
    "copy_runtime_resources",
    "copy_vc_runtime",
    "deterministic_zip",
    "git_text",
    "is_windows_runtime",
    "iter_files",
    "load_portable_config",
    "locked_versions",
    "project_metadata",
    "remove_tree",
    "run_checked",
    "safe_relative",
    "sha256_file",
    "utc_now",
    "validate_forbidden_paths",
    "write_checksums",
    "write_json",
]
