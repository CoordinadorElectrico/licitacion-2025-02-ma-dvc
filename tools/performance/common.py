"""Primitivas compartidas por el protocolo formal de rendimiento."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeAlias

JSONScalar: TypeAlias = None | bool | int | float | str
JSONValue: TypeAlias = JSONScalar | list["JSONValue"] | dict[str, "JSONValue"]


def utc_now_iso() -> str:
    """Entrega una marca UTC estable con precisión de microsegundos."""

    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


def sha256_file(path: Path, *, chunk_size: int = 1024 * 1024) -> str:
    """Calcula SHA-256 sin cargar el archivo completo en memoria."""

    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def atomic_write_json(path: Path, payload: Mapping[str, JSONValue]) -> None:
    """Escribe JSON UTF-8 mediante reemplazo atómico en el mismo volumen."""

    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        temporary_path.replace(path)
    except BaseException:
        temporary_path.unlink(missing_ok=True)
        raise


def load_json_object(path: Path) -> dict[str, JSONValue]:
    """Carga un objeto JSON y rechaza raíces de otro tipo."""

    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"Se esperaba un objeto JSON en {path}.")
    return {str(key): value for key, value in raw.items()}


def command_display(command: Sequence[str]) -> str:
    """Representa un comando sin alterar sus argumentos."""

    return " ".join(_quote_argument(argument) for argument in command)


def _quote_argument(argument: str) -> str:
    if not argument:
        return '""'
    if any(character.isspace() or character in {'"', "&", "|", "<", ">"} for character in argument):
        return '"' + argument.replace('"', '\\"') + '"'
    return argument
