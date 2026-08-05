"""Acceso centralizado a la versión instalada de la aplicación."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version

DISTRIBUTION_NAME = "licitacion-2025-02-ma-dvc"
_FALLBACK_VERSION = "0.4.0.dev0"


def installed_version() -> str:
    """Devuelve la versión PEP 440 instalada del paquete.

    El fallback permite ejecutar pruebas directamente desde el árbol de fuentes
    antes de instalar el proyecto. En una instalación editable o desde wheel,
    la fuente de verdad es la metadata declarada en ``pyproject.toml``.
    """

    try:
        return version(DISTRIBUTION_NAME)
    except PackageNotFoundError:
        return _FALLBACK_VERSION


def display_version(package_version: str) -> str:
    """Convierte una versión PEP 440 a una etiqueta legible para el operador."""

    if ".dev" not in package_version:
        return package_version

    release, development = package_version.split(".dev", maxsplit=1)
    return f"{release}-dev" if development == "0" else f"{release}-dev.{development}"


__version__ = installed_version()
__version_label__ = display_version(__version__)
