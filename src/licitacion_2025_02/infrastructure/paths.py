"""Resolución centralizada de rutas del proyecto."""

from __future__ import annotations

import os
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


def execution_reference_root(repo_root: Path, *anchors: Path) -> Path:
    """Selecciona una raíz portable para rutas de una ejecución.

    En modo in-place todas las rutas operacionales viven bajo ``repo_root`` y
    se conserva esa referencia histórica. En una corrida inmutable los
    artefactos pueden residir bajo un ``--runs-dir`` externo; en ese caso se
    usa el ancestro común de los anclajes externos, evitando rutas absolutas y
    sin asumir que la raíz de corridas debe estar dentro del repositorio.
    """

    resolved_repo = repo_root.resolve()
    resolved_anchors = tuple(anchor.resolve() for anchor in anchors)
    external = tuple(
        anchor for anchor in resolved_anchors if not anchor.is_relative_to(resolved_repo)
    )
    if not external:
        return resolved_repo
    try:
        common = Path(os.path.commonpath([str(anchor) for anchor in external])).resolve()
    except ValueError as exc:
        raise ExecutionError(
            "Los artefactos externos de una ejecución no comparten una raíz portable."
        ) from exc
    if common == Path(common.anchor):
        raise ExecutionError(
            "La raíz común de artefactos externos es demasiado amplia para registrarla."
        )
    return common


def relative_to_root(path: Path, root: Path) -> str:
    """Devuelve una ruta POSIX relativa y falla si escapa de la raíz."""

    return path.resolve().relative_to(root.resolve()).as_posix()


__all__ = [
    "ProjectPaths",
    "ensure_directory",
    "ensure_parent",
    "execution_reference_root",
    "find_project_root",
    "is_project_root",
    "relative_to_root",
    "resolve_path",
]
