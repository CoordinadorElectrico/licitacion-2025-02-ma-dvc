"""Pruebas de configuración uniforme de logging."""

from __future__ import annotations

import logging
from io import StringIO
from pathlib import Path

import pytest

from licitacion_2025_02.infrastructure.logging import (
    configure_logging,
    get_logger,
    parse_log_level,
)


def test_log_level_parsing() -> None:
    assert parse_log_level("info") == logging.INFO
    assert parse_log_level(logging.ERROR) == logging.ERROR
    with pytest.raises(ValueError, match="Nivel"):
        parse_log_level("verbose")


def test_logging_writes_stream_and_file(tmp_path: Path) -> None:
    stream = StringIO()
    log_path = tmp_path / "run.log"
    configure_logging("INFO", stream=stream, log_file=log_path, force=True)
    get_logger("ma_dvc.test").info("ejecución correcta")
    assert "ma_dvc.test" in stream.getvalue()
    assert "ejecución correcta" in log_path.read_text(encoding="utf-8")
