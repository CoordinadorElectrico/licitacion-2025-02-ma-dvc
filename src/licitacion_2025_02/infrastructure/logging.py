"""Configuración uniforme de logging para comandos y etapas."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TextIO

_DEFAULT_FORMAT = "%(asctime)s | %(levelname)s | %(name)s | %(message)s"


def parse_log_level(value: str | int) -> int:
    """Convierte nombres de nivel a constantes de :mod:`logging`."""

    if isinstance(value, int):
        return value
    normalized = str(value).strip().upper()
    level = logging.getLevelName(normalized)
    if not isinstance(level, int):
        valid = "DEBUG, INFO, WARNING, ERROR, CRITICAL"
        raise ValueError(f"Nivel de logging inválido: {value!r}. Use {valid}.")
    return level


def configure_logging(
    level: str | int = "INFO",
    *,
    log_file: Path | None = None,
    stream: TextIO | None = None,
    force: bool = False,
) -> None:
    """Configura una salida de consola y, opcionalmente, archivo UTF-8."""

    handlers: list[logging.Handler] = [logging.StreamHandler(stream)]
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))

    logging.basicConfig(
        level=parse_log_level(level),
        format=_DEFAULT_FORMAT,
        handlers=handlers,
        force=force,
    )


def get_logger(name: str) -> logging.Logger:
    """Devuelve un logger con nombre estable del proyecto."""

    return logging.getLogger(name)


__all__ = ["configure_logging", "get_logger", "parse_log_level"]
