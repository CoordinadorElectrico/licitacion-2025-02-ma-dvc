"""Preparación del runtime operacional escribible para la distribución portable."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

from .._version import __version__
from .workspace import WorkspaceLayout, assert_workspace_writable, resolve_workspace

PORTABLE_MARKER = "MA-DVC.portable.json"
_RUNTIME_MARKER = ".ma-dvc-runtime.json"
_COPY_DIRECTORIES = (
    "config",
    "templates",
    "inputs/reference",
    "inputs/master",
    "inputs/annual",
    "inputs/semester",
    "src",
)
_COPY_FILES = (
    "pyproject.toml",
    "MANIFEST.in",
    "NOTICE.md",
    "SECURITY.md",
    "VERSION.json",
    "PROVENANCE.json",
)


def is_portable_root(root: Path) -> bool:
    """Indica si la raíz corresponde a un bundle portable construido."""

    return (root.expanduser().resolve() / PORTABLE_MARKER).is_file()


def prepare_operational_root(
    product_root: Path,
    *,
    workspace_root: Path | None = None,
    version: str | None = None,
) -> Path:
    """Materializa una raíz escribible sin alterar el bundle portable.

    En modo fuente devuelve la raíz recibida. En modo portable copia únicamente
    código y recursos versionados al workspace externo; los inputs mensuales se
    incorporan después mediante el servicio de ingreso auditable.
    """

    source = product_root.expanduser().resolve()
    if not is_portable_root(source):
        return source

    workspace = resolve_workspace(workspace_root).prepare()
    release = (version or __version__).strip() or "unknown"
    target = (workspace.root / "runtime" / release).resolve()
    target.mkdir(parents=True, exist_ok=True)
    assert_workspace_writable(target)

    for relative in _COPY_DIRECTORIES:
        origin = source / relative
        if origin.is_dir():
            shutil.copytree(
                origin, target / relative, dirs_exist_ok=True, copy_function=shutil.copy2
            )

    for relative in _COPY_FILES:
        origin = source / relative
        if not origin.is_file():
            continue
        destination = target / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(origin, destination)

    marker = {
        "schema_version": "1.0.0",
        "product_root": source.as_posix(),
        "operational_root": target.as_posix(),
        "workspace_root": workspace.root.as_posix(),
        "version": release,
        "portable": True,
    }
    temporary = target / f".{_RUNTIME_MARKER}.tmp"
    temporary.write_text(
        json.dumps(marker, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.replace(temporary, target / _RUNTIME_MARKER)
    return target


def operational_layout(
    product_root: Path,
    *,
    workspace_root: Path | None = None,
    version: str | None = None,
) -> tuple[Path, WorkspaceLayout]:
    """Devuelve raíz operacional y layout de workspace coherentes."""

    layout = resolve_workspace(workspace_root).prepare()
    root = prepare_operational_root(product_root, workspace_root=layout.root, version=version)
    return root, layout


__all__ = [
    "PORTABLE_MARKER",
    "is_portable_root",
    "operational_layout",
    "prepare_operational_root",
]
