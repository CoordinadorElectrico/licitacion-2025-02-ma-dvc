"""Resolución centralizada de rutas del proyecto."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ..domain.errors import ExecutionError


@dataclass(frozen=True, slots=True)
class ProjectPaths:
    """Directorios principales derivados de una única raíz de proyecto."""

    root: Path

    @property
    def config(self) -> Path:
        return self.root / "config"

    @property
    def data(self) -> Path:
        return self.root / "data"

    @property
    def inputs(self) -> Path:
        return self.root / "inputs"

    @property
    def reports(self) -> Path:
        return self.root / "reports"

    @property
    def templates(self) -> Path:
        return self.root / "templates"

    @property
    def src(self) -> Path:
        return self.root / "src"


def _candidate_directory(start: Path) -> Path:
    resolved = start.resolve()
    return resolved.parent if resolved.is_file() else resolved


def is_project_root(path: Path) -> bool:
    """Determina si una carpeta presenta los marcadores del repositorio."""

    return (path / "pyproject.toml").is_file() and (path / "src").is_dir()


def find_project_root(start: Path | None = None) -> Path:
    """Busca la raíz del proyecto desde una ruta cualquiera.

    A diferencia de la implementación histórica, exige simultáneamente
    ``pyproject.toml`` y ``src/``; de esa forma evita aceptar por accidente una
    carpeta padre que solo contiene otro directorio llamado ``src``.
    """

    current = _candidate_directory(start or Path.cwd())
    for candidate in (current, *current.parents):
        if is_project_root(candidate):
            return candidate
    raise ExecutionError(
        f"No se encontró la raíz del proyecto desde: {current}. Se esperaban pyproject.toml y src/."
    )


def resolve_path(root: Path, path: str | Path) -> Path:
    """Resuelve una ruta absoluta o relativa a la raíz indicada."""

    candidate = Path(path)
    return candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()


def ensure_directory(path: Path) -> Path:
    """Crea una carpeta y devuelve su ruta resuelta."""

    resolved = path.resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    return resolved


def ensure_parent(path: Path) -> Path:
    """Crea la carpeta padre de un archivo y devuelve la ruta resuelta."""

    resolved = path.resolve()
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


def relative_to_root(path: Path, root: Path) -> str:
    """Devuelve una ruta POSIX relativa y falla si escapa de la raíz."""

    return path.resolve().relative_to(root.resolve()).as_posix()


__all__ = [
    "ProjectPaths",
    "ensure_directory",
    "ensure_parent",
    "find_project_root",
    "is_project_root",
    "relative_to_root",
    "resolve_path",
]
