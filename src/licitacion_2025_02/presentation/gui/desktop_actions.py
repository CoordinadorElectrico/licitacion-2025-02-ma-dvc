"""Acciones de escritorio explícitas para archivos y carpetas de artefactos."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any


class DesktopTargetUnavailable(RuntimeError):
    pass


def open_result_target(
    result: Mapping[str, Any],
    *,
    reveal: bool = False,
) -> Path:
    target = extract_target_path(result)
    if target is None:
        raise DesktopTargetUnavailable("La operación no entregó una ruta de artefacto para abrir.")
    return open_desktop_path(target, reveal=reveal)


def extract_target_path(result: Mapping[str, Any]) -> Path | None:
    preferred = (
        "path",
        "target",
        "artifact_path",
        "report_path",
        "technical_report",
        "official_report",
        "package_path",
        "publication_dir",
        "run_dir",
        "value",
    )
    for key in preferred:
        value = result.get(key)
        path = _path_from(value)
        if path is not None:
            return path
    for value in result.values():
        if isinstance(value, Mapping):
            nested = extract_target_path(value)
            if nested is not None:
                return nested
    return None


def open_desktop_path(path: Path, *, reveal: bool = False) -> Path:
    resolved = path.expanduser().resolve()
    if not resolved.exists():
        raise DesktopTargetUnavailable(f"No existe el artefacto solicitado: {resolved}")
    target = resolved.parent if reveal and resolved.is_file() else resolved
    startfile = getattr(os, "startfile", None)
    if not callable(startfile):
        raise DesktopTargetUnavailable(
            "La apertura automática está disponible en la aplicación Windows."
        )
    startfile(str(target))
    return resolved


def _path_from(value: object) -> Path | None:
    if isinstance(value, Path):
        return value
    if isinstance(value, str) and value.strip():
        candidate = Path(value.strip())
        if candidate.exists():
            return candidate
    return None


__all__ = [
    "DesktopTargetUnavailable",
    "extract_target_path",
    "open_desktop_path",
    "open_result_target",
]
