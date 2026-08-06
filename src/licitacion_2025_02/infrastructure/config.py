"""Carga y escritura segura de configuración estructurada."""

from __future__ import annotations

import json
import os
import tempfile
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

from ..domain.errors import (
    ConfigurationFileNotFoundError,
    ConfigurationFormatError,
)

type JsonScalar = bool | int | float | str | None
type JsonValue = JsonScalar | list[JsonValue] | dict[str, JsonValue]
type JsonObject = dict[str, JsonValue]


def _read_required_text(path: Path, *, encoding: str = "utf-8") -> str:
    resolved = path.resolve()
    if not resolved.exists():
        raise ConfigurationFileNotFoundError(f"No existe el archivo de configuración: {resolved}")
    text = resolved.read_text(encoding=encoding).strip()
    if not text:
        raise ConfigurationFormatError(f"El archivo de configuración está vacío: {resolved}")
    return text


def load_json_object(path: Path) -> JsonObject:
    """Carga un JSON cuyo nodo raíz debe ser un objeto."""

    text = _read_required_text(path)
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigurationFormatError(
            f"JSON inválido en {path.resolve()}: línea {exc.lineno}, columna {exc.colno}."
        ) from exc
    if not isinstance(data, dict):
        raise ConfigurationFormatError(
            f"El JSON debe contener un objeto en la raíz: {path.resolve()}"
        )
    return cast(JsonObject, data)


def load_toml_object(path: Path) -> dict[str, Any]:
    """Carga un TOML cuyo nodo raíz es siempre un objeto."""

    text = _read_required_text(path)
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigurationFormatError(f"TOML inválido en {path.resolve()}: {exc}") from exc


def get_mapping(
    data: Mapping[str, Any],
    key: str,
    *,
    required: bool = False,
) -> Mapping[str, Any]:
    """Obtiene una sección de configuración y valida que sea un mapping."""

    value = data.get(key)
    if value is None and not required:
        return {}
    if not isinstance(value, Mapping):
        qualifier = "obligatoria" if required else ""
        raise ConfigurationFormatError(
            f"La sección {qualifier} {key!r} debe ser un objeto de configuración."
        )
    return value


def write_json_atomic(
    path: Path,
    data: Mapping[str, Any],
    *,
    indent: int = 2,
) -> None:
    """Escribe JSON mediante reemplazo atómico en el mismo filesystem."""

    destination = path.resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=indent) + "\n"

    fd, temporary_name = tempfile.mkstemp(
        prefix=f".{destination.name}.",
        suffix=".tmp",
        dir=destination.parent,
        text=True,
    )
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as file:
            file.write(payload)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, destination)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise


def load_calendar_config(repo_root: Path) -> tuple[Path | None, JsonObject]:
    """Carga el calendario canónico y lo adapta al mapping histórico.

    La fuente productiva es ``config/calendar/exceptions.toml``. El JSON de
    ``v0.3.1`` se admite únicamente como fallback temporal para consumidores
    externos que aún no hayan migrado.
    """

    canonical_path = (repo_root / "config" / "calendar" / "exceptions.toml").resolve()
    if canonical_path.exists():
        from .project_config import load_operational_calendar_config

        calendar = load_operational_calendar_config(canonical_path)
        return canonical_path, cast(JsonObject, calendar.to_legacy_mapping())

    legacy_path = (repo_root / "config" / "calendario_operacional.json").resolve()
    if legacy_path.exists():
        return legacy_path, load_json_object(legacy_path)
    return None, {}


# Alias temporal para migrar los scripts v0.3.1 sin duplicar la implementación.
load_json = load_json_object


__all__ = [
    "JsonObject",
    "JsonScalar",
    "JsonValue",
    "get_mapping",
    "load_calendar_config",
    "load_json",
    "load_json_object",
    "load_toml_object",
    "write_json_atomic",
]
