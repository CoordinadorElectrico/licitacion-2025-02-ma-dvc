"""Integración mínima con el sistema operativo sin shells de scripting."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from ..domain.errors import ExecutionError
from .runtime_encoding import utf8_child_environment


def open_path(path: Path) -> None:
    """Abre un archivo o carpeta mediante la integración nativa del sistema."""

    target = path.expanduser().resolve()
    if not target.exists():
        raise FileNotFoundError(f"No existe la ruta que se desea abrir: {target}")

    if os.name == "nt":
        startfile: Any | None = vars(os).get("startfile")
        if startfile is None:
            raise ExecutionError("Windows no expone os.startfile en este runtime.")
        try:
            startfile(str(target))
        except OSError as exc:
            raise ExecutionError(f"Windows no pudo abrir la ruta: {target}.") from exc
        return

    executable = shutil.which("open" if sys_platform_is_macos() else "xdg-open")
    if executable is None:
        raise ExecutionError("No existe integración gráfica para abrir la ruta solicitada.")
    try:
        subprocess.Popen(  # noqa: S603
            [executable, str(target)],
            env=utf8_child_environment(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as exc:
        raise ExecutionError(f"No fue posible abrir la ruta: {target}.") from exc


def sys_platform_is_macos() -> bool:
    """Aísla la decisión de plataforma para permitir pruebas deterministas."""

    import sys

    return sys.platform == "darwin"


__all__ = ["open_path", "sys_platform_is_macos"]
