"""Resolución del workspace operacional separado del repositorio."""

from __future__ import annotations

import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from ..domain.errors import WorkspaceError

WORKSPACE_ENV = "MA_DVC_WORKSPACE"
_VENDOR = "CoordinadorElectrico"
_PRODUCT = "ma-dvc"
_WINDOWS_PRODUCT = "MA-DVC"


@dataclass(frozen=True, slots=True)
class WorkspaceLayout:
    """Directorios operacionales derivados de una única raíz externa."""

    root: Path
    runs: Path
    packages: Path
    logs: Path
    exports: Path

    @classmethod
    def from_root(cls, root: Path) -> WorkspaceLayout:
        resolved = root.expanduser().resolve()
        return cls(
            root=resolved,
            runs=resolved / "runs",
            packages=resolved / "packages",
            logs=resolved / "logs",
            exports=resolved / "exports",
        )

    def prepare(self) -> WorkspaceLayout:
        for directory in (self.root, self.runs, self.packages, self.logs, self.exports):
            directory.mkdir(parents=True, exist_ok=True)
        assert_workspace_writable(self.root)
        return self

    def to_dict(self) -> dict[str, str]:
        return {key: value.as_posix() for key, value in asdict(self).items()}


def default_workspace_root(
    *,
    environment: dict[str, str] | None = None,
    home: Path | None = None,
    os_name: str | None = None,
) -> Path:
    """Obtiene una raíz sin privilegios administrativos y fuera del código."""

    env = os.environ if environment is None else environment
    explicit = env.get(WORKSPACE_ENV, "").strip()
    if explicit:
        return Path(os.path.expandvars(explicit)).expanduser().resolve()

    resolved_home = (home or Path.home()).expanduser().resolve()
    platform_name = os.name if os_name is None else os_name
    if platform_name == "nt":
        local_app_data = env.get("LOCALAPPDATA", "").strip()
        base = (
            Path(os.path.expandvars(local_app_data)).expanduser()
            if local_app_data
            else resolved_home / "AppData" / "Local"
        )
        return (base / _WINDOWS_PRODUCT).resolve()

    xdg_state = env.get("XDG_STATE_HOME", "").strip()
    base = Path(xdg_state).expanduser() if xdg_state else resolved_home / ".local" / "state"
    return (base / _VENDOR / _PRODUCT).resolve()


def resolve_workspace(
    root: Path | None = None,
    *,
    environment: dict[str, str] | None = None,
) -> WorkspaceLayout:
    """Resuelve el workspace explícito, por entorno o por convención del SO."""

    selected = root if root is not None else default_workspace_root(environment=environment)
    return WorkspaceLayout.from_root(selected)


def assert_workspace_separated(repo_root: Path, workspace: WorkspaceLayout) -> None:
    """Impide que el default productivo sea el repositorio o un subdirectorio."""

    repository = repo_root.resolve()
    root = workspace.root.resolve()
    if root == repository or root.is_relative_to(repository):
        raise WorkspaceError(
            "El workspace productivo no puede vivir dentro del repositorio.",
            observed=root.as_posix(),
            expected="carpeta operacional externa al repositorio",
            action=(
                f"Defina {WORKSPACE_ENV} o use --runs-dir con una ruta externa, "
                "por ejemplo C:\\MA-DVC-Workspace."
            ),
        )


def assert_workspace_writable(path: Path) -> None:
    """Comprueba escritura y reemplazo atómico antes de una ejecución larga."""

    root = path.expanduser().resolve()
    try:
        root.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(prefix=".workspace-", dir=root, text=False)
        temporary = Path(temporary_name)
        with os.fdopen(fd, "wb") as file:
            file.write("áéíóú UTF-8\n".encode())
            file.flush()
            os.fsync(file.fileno())
        target = root / ".workspace-atomic-probe"
        os.replace(temporary, target)
        target.unlink()
    except OSError as exc:
        raise WorkspaceError(
            "La carpeta operacional no admite escritura atómica.",
            observed=f"{root.as_posix()}: {exc}",
            expected="directorio escribible sin elevación administrativa",
            action="Seleccione otra carpeta de workspace y ejecute nuevamente ma-dvc doctor.",
        ) from exc


def default_runs_root(repo_root: Path, explicit: Path | None = None) -> Path:
    """Resuelve la raíz de corridas; lo explícito conserva compatibilidad."""

    if explicit is not None:
        return explicit.expanduser().resolve()
    layout = resolve_workspace()
    assert_workspace_separated(repo_root, layout)
    return layout.prepare().runs


def default_package_root(repo_root: Path, explicit: Path | None = None) -> Path:
    """Resuelve la raíz de packages oficiales fuera del repositorio."""

    if explicit is not None:
        return explicit.expanduser().resolve()
    layout = resolve_workspace()
    assert_workspace_separated(repo_root, layout)
    return (layout.prepare().packages / "official").resolve()


__all__ = [
    "WORKSPACE_ENV",
    "WorkspaceLayout",
    "assert_workspace_separated",
    "assert_workspace_writable",
    "default_package_root",
    "default_runs_root",
    "default_workspace_root",
    "resolve_workspace",
]
